import csv
import io
import json
import os
import re
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from unittest.mock import patch

import app as app_module
from app import AppSettings, ApplicationHandler, LayerSettings, load_settings, serialize_settings
from scanner import ScanConfig, read_prefix


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        source = self.root / "src" / "app.py"
        source.parent.mkdir()
        source.write_text("print('local')\n", encoding="utf-8")
        self.settings_path = self.root / "conf" / "settings.json"
        default_settings = AppSettings(
            ScanConfig(),
            "http://localhost:11434",
            "",
            "system",
            app_module.DEFAULT_GENERATION_PROMPT,
        )
        self.default_settings = default_settings
        settings_patcher = patch.multiple(
            app_module,
            PROJECT_DIR=self.root,
            SETTINGS_PATH=self.settings_path,
            DATASETS_DIR=self.root / "datasets",
            LOGS_DIR=self.root / "logs",
            GENERATION_LOG_PATH=self.root / "logs" / "generation_log.csv",
            PROMPT_BACKUP_PATH=self.root / "conf" / "prompt_backup.txt",
            app_settings=default_settings,
        )
        settings_patcher.start()
        self.addCleanup(settings_patcher.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), ApplicationHandler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def _post_scan(self, payload):
        return self._request_json("/api/scan", payload)

    def _request_json(self, path, payload, method="POST"):
        request = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method=method,
        )
        return urlopen(request)

    def test_homepage_serves_web_interface(self):
        with urlopen(self.base_url) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("text/html", response.headers["Content-Type"])
            page = response.read()
            self.assertIn(b"AI Reverse User Story Creation", page)
            self.assertIn(b'id="ollama-test"', page)
            self.assertIn(b'id="ollama-status"', page)
            self.assertIn(b'id="next-stories-button"', page)
            self.assertIn(b'data-view="create-stories"', page)
            self.assertIn(b'id="layer-workflow"', page)
            self.assertIn(b'data-layer="4"', page)
            self.assertIn(b'id="layer-error-2"', page)
            self.assertIn(b'id="settings-layer-prompt-2"', page)
            self.assertIn(b'data-settings-tab="ollama"', page)
            self.assertIn(b"Dataset Visualization", page)
            self.assertIn(b"Analysis History", page)
            self.assertIn(b'data-dataset-view="cards"', page)
            self.assertIn(b'data-dataset-view="table"', page)
            self.assertIn(b'data-dataset-view="raw"', page)
            self.assertIn(b'id="layer-performance-tbody"', page)
            self.assertIn(b"Software Engineer Project", page)

    def test_layer_run_client_includes_conflict_code_in_feedback(self):
        with urlopen(f"{self.base_url}/app.js") as response:
            self.assertEqual(response.status, 200)
            script = response.read().decode("utf-8")

        self.assertIn("response.status === 409", script)
        self.assertIn("result.code", script)

    def test_layer_status_endpoint_returns_per_repository_state(self):
        query = urlencode({"root": str(self.root)})
        with urlopen(f"{self.base_url}/api/layers/status?{query}") as response:
            result = json.loads(response.read())

        self.assertEqual(result["root"], str(self.root))
        self.assertEqual(
            [result["layers"][str(layer)]["status"] for layer in range(1, 5)],
            ["pending"] * 4,
        )
        self.assertIsNone(result["active_job"])

    def test_layer_status_endpoint_returns_persisted_layer_error(self):
        state_path = app_module.state_path_for(self.root, self.root / "datasets")
        state = app_module.load_pipeline_state(state_path, self.root)
        state["layers"]["2"].update({
            "status": "error",
            "error": "The model returned an invalid response.",
        })
        app_module.save_pipeline_state(state_path, state)
        query = urlencode({"root": str(self.root)})

        with urlopen(f"{self.base_url}/api/layers/status?{query}") as response:
            result = json.loads(response.read())

        self.assertEqual(
            result["layers"]["2"]["error"],
            "The model returned an invalid response.",
        )

    def test_layer_run_accepts_cpu_layer_without_available_model_selectors(self):
        state = {"root": str(self.root), "running_layer": 1}
        with patch("app.start_layer_job", return_value=state) as start:
            with self._request_json(
                "/api/layers/run",
                {
                    "root": str(self.root),
                    "layer": 1,
                    "models": {"2": "", "3": "", "4": ""},
                },
            ) as response:
                result = json.loads(response.read())

        self.assertEqual(result, {"accepted": True, "state": state})
        self.assertEqual(response.status, 202)
        self.assertEqual(start.call_args.args[2], 1)
        self.assertEqual(start.call_args.args[3], app_module.app_settings)

    def test_layer_run_rejects_an_invalid_layer_number(self):
        with self.assertRaises(HTTPError) as error:
            self._request_json(
                "/api/layers/run",
                {"root": str(self.root), "layer": 5},
            )

        self.assertEqual(error.exception.code, 400)
        self.assertIn("between 1 and 4", json.loads(error.exception.read())["error"])

    def test_layer_run_conflict_identifies_the_active_layer(self):
        finished = threading.Event()
        active_thread = threading.Thread(target=finished.wait, daemon=True)
        active_thread.start()
        self.addCleanup(active_thread.join, timeout=2)
        self.addCleanup(finished.set)
        active_job = {
            "key": "another-repository",
            "state": {
                "root": str(self.root / "another-repository"),
                "running_layer": 4,
            },
            "thread": active_thread,
        }

        with patch.object(app_module, "_active_layer_job", active_job):
            query = urlencode({"root": str(self.root)})
            with urlopen(f"{self.base_url}/api/layers/status?{query}") as response:
                status = json.loads(response.read())
            self.assertEqual(status["active_job"]["layer"], 4)
            self.assertEqual(
                status["active_job"]["root"],
                str(self.root / "another-repository"),
            )

            with self.assertRaises(HTTPError) as error:
                self._request_json(
                    "/api/layers/run",
                    {"root": str(self.root), "layer": 1},
                )

        self.assertEqual(error.exception.code, 409)
        body = json.loads(error.exception.read())
        self.assertEqual(body["code"], "job_in_progress")
        self.assertEqual(body["active_job"]["layer"], 4)
        self.assertEqual(body["active_job"]["root"], str(self.root / "another-repository"))

    def test_layer_four_rerun_conflict_has_a_specific_code(self):
        state_path = app_module.state_path_for(self.root, self.root / "datasets")
        state = app_module.load_pipeline_state(state_path, self.root)
        state["layers"]["1"].update({
            "status": "completed",
            "report": {"modules_correlated": 1},
        })
        state["layers"]["2"].update({
            "status": "completed",
            "report": {"rules_approved": 1},
        })
        state["layers"]["3"].update({
            "status": "completed",
            "report": {"base_stories": 1},
        })
        state["layers"]["4"].update({
            "status": "completed",
            "report": {"final_stories": 1},
        })
        app_module.save_pipeline_state(state_path, state)

        with self.assertRaises(HTTPError) as error:
            self._request_json(
                "/api/layers/run",
                {"root": str(self.root), "layer": 4},
            )

        self.assertEqual(error.exception.code, 409)
        body = json.loads(error.exception.read())
        self.assertEqual(body["code"], "layer_already_completed")

    def test_source_prefix_is_bounded_and_stays_inside_repository(self):
        self.assertEqual(read_prefix(self.root, "src/app.py", 5), "print")
        with self.assertRaises(ValueError):
            read_prefix(self.root, "../outside.py", 5)

    def test_scan_returns_compatible_source_files(self):
        with self._post_scan({"root": str(self.root)}) as response:
            result = json.loads(response.read())

        self.assertEqual(result["file_count"], 1)
        self.assertEqual(result["files"][0]["path"], "src/app.py")
        self.assertEqual(result["extensions"], {".py": 1})

    def test_scan_reports_invalid_repository_path(self):
        with self.assertRaises(HTTPError) as error:
            self._post_scan({"root": str(self.root / "missing")})

        self.assertEqual(error.exception.code, 400)
        body = json.loads(error.exception.read())
        self.assertIn("Could not analyze", body["error"])

    def test_scan_requires_a_repository_path(self):
        with self.assertRaises(HTTPError) as error:
            self._post_scan({})

        self.assertEqual(error.exception.code, 400)
        self.assertIn("Provide the repository path", json.loads(error.exception.read())["error"])

    def test_missing_settings_file_is_created_with_scanner_defaults(self):
        settings = load_settings(self.settings_path)

        self.assertTrue(self.settings_path.is_file())
        self.assertEqual(settings, self.default_settings)
        self.assertEqual(json.loads(self.settings_path.read_text(encoding="utf-8")), serialize_settings(settings))

    def test_legacy_settings_are_migrated_with_ollama_defaults(self):
        settings = AppSettings(ScanConfig(), "http://localhost:11434", "", "system", app_module.DEFAULT_GENERATION_PROMPT)
        legacy = serialize_settings(settings)
        legacy.pop("ollama")
        legacy.pop("ui")
        legacy.pop("generation_prompt")
        self.settings_path.parent.mkdir(parents=True)
        self.settings_path.write_text(json.dumps(legacy), encoding="utf-8")

        loaded = load_settings(self.settings_path)

        self.assertEqual(loaded, settings)
        self.assertIn("ollama", json.loads(self.settings_path.read_text(encoding="utf-8")))
        self.assertIn("generation_prompt", json.loads(self.settings_path.read_text(encoding="utf-8")))
        self.assertIn("layers", json.loads(self.settings_path.read_text(encoding="utf-8")))

    def test_settings_are_saved_as_json_and_used_by_scanner(self):
        javascript = self.root / "src" / "client.js"
        javascript.write_text("console.log('local');\n", encoding="utf-8")
        payload = {
            "scan": {
                "max_file_bytes": 100_000,
                "include_extensions": [".js"],
                "ignore_dirs": ["node_modules"],
                "sensitive_patterns": [".env", "*.pem"],
            },
            "ollama": {"base_url": "http://127.0.0.1:11434", "model": "qwen2.5:7b"},
            "ui": {"theme": "system"},
            "story_language": "en",
            "generation_prompt": app_module.DEFAULT_GENERATION_PROMPT,
            "layers": serialize_settings(self.default_settings)["layers"],
        }
        payload["layers"]["2"]["model"] = "local-model"
        payload["layers"]["2"]["prompt"] = "Review {{code}} and cite literal evidence."

        with self._request_json("/api/settings", payload) as response:
            saved = json.loads(response.read())

        self.assertEqual({key: saved[key] for key in payload}, payload)
        self.assertEqual(
            saved["defaults"]["layer_prompts"]["2"],
            app_module.DEFAULT_LAYER_PROMPTS["2"],
        )
        self.assertEqual(json.loads(self.settings_path.read_text(encoding="utf-8")), payload)
        self.assertEqual(saved["layers"]["2"]["prompt"], payload["layers"]["2"]["prompt"])

        with self._post_scan({"root": str(self.root)}) as response:
            result = json.loads(response.read())
        self.assertEqual([item["path"] for item in result["files"]], ["src/client.js"])

    def test_invalid_settings_are_rejected(self):
        payload = {
            "scan": {
                "max_file_bytes": 0,
                "include_extensions": [".py"],
                "ignore_dirs": [],
                "sensitive_patterns": [],
            }
        }

        with self.assertRaises(HTTPError) as error:
            self._request_json("/api/settings", payload)

        self.assertEqual(error.exception.code, 400)
        self.assertFalse(self.settings_path.exists())

    def test_settings_get_includes_original_layer_prompts_and_model_defaults(self):
        with urlopen(f"{self.base_url}/api/settings") as response:
            config = json.loads(response.read())

        self.assertEqual(config["defaults"]["layer_models"], app_module.DEFAULT_LAYER_MODELS)
        self.assertEqual(config["defaults"]["layer_prompts"], app_module.DEFAULT_LAYER_PROMPTS)
        self.assertEqual(config["layers"]["2"]["prompt"], app_module.DEFAULT_LAYER_PROMPTS["2"])

    def test_layer_settings_reject_prompt_missing_required_template_variable(self):
        payload = serialize_settings(self.default_settings)
        payload["layers"]["2"]["prompt"] = "Extract literal rules without source input."

        with self.assertRaises(HTTPError) as error:
            self._request_json("/api/settings", payload)

        self.assertEqual(error.exception.code, 400)
        self.assertIn("{{code}}", json.loads(error.exception.read())["error"])

    def test_layer_run_rejects_configured_model_not_installed_in_ollama(self):
        layer_settings = dict(self.default_settings.layer_settings)
        layer_settings["2"] = LayerSettings(
            "missing-model",
            app_module.DEFAULT_LAYER_PROMPTS["2"],
        )
        configured = AppSettings(
            self.default_settings.scan,
            self.default_settings.ollama_base_url,
            self.default_settings.ollama_model,
            self.default_settings.ui_theme,
            self.default_settings.generation_prompt,
            layer_settings,
        )
        output_dir = self.root / "datasets"
        state_path = app_module.state_path_for(self.root, output_dir)
        state = app_module.load_pipeline_state(state_path, self.root)
        state["layers"]["1"].update({
            "status": "completed",
            "report": {"modules_correlated": 1},
        })
        app_module.save_pipeline_state(state_path, state)
        with patch.object(app_module, "app_settings", configured):
            with patch("app.get_ollama_models", return_value=["installed-model"]):
                with self.assertRaises(HTTPError) as error:
                    self._request_json(
                        "/api/layers/run",
                        {
                            "root": str(self.root),
                            "layer": 2,
                            "models": {"2": "installed-model"},
                        },
                    )

        self.assertEqual(error.exception.code, 409)
        body = json.loads(error.exception.read())
        self.assertEqual(body["code"], "layer_model_not_installed")
        self.assertIn("is not installed", body["error"])

    def test_ollama_models_endpoint_lists_generation_models(self):
        response_body = {
            "models": [
                {"name": "qwen:latest", "capabilities": ["completion", "tools"]},
                {"name": "nomic-embed-text:latest", "capabilities": ["embedding"]},
                {"name": "legacy-model"},
            ]
        }

        with patch("app.urlopen", return_value=io.BytesIO(json.dumps(response_body).encode("utf-8"))):
            with self._request_json(
                "/api/ollama/models",
                {"base_url": "http://localhost:11434"},
            ) as response:
                result = json.loads(response.read())

        self.assertEqual(result, {"models": ["qwen:latest", "legacy-model"]})

    def test_ollama_models_endpoint_reports_unavailable_service(self):
        with patch("app.urlopen", side_effect=URLError("connection refused")):
            with self.assertRaises(HTTPError) as error:
                self._request_json("/api/ollama/models", {"base_url": "http://localhost:11434"})

        self.assertEqual(error.exception.code, 503)
        self.assertIn("Ollama is not accessible", json.loads(error.exception.read())["error"])

    def test_ollama_models_endpoint_rejects_non_local_url(self):
        with patch("app.urlopen") as request:
            with self.assertRaises(HTTPError) as error:
                self._request_json("/api/ollama/models", {"base_url": "https://example.com"})

        self.assertEqual(error.exception.code, 400)
        self.assertIn("local Ollama address", json.loads(error.exception.read())["error"])
        request.assert_not_called()

    def test_generate_writes_one_notebook_format_row_per_feature(self):
        response_body = json.dumps(
            {
                "nome_da_feature": "Login",
                "action": "Como usuário, quero entrar para acessar minha conta.",
            }
        )
        ollama_responses = [
            io.BytesIO(json.dumps({"models": [{"name": "local-model"}]}).encode("utf-8")),
            io.BytesIO(json.dumps({"response": f"[{response_body}]"}).encode("utf-8")),
        ]

        with patch("app.urlopen", side_effect=ollama_responses):
            with self._request_json("/api/generate", {"root": str(self.root)}) as response:
                result = json.loads(response.read())

        output_path = Path(result["output_path"])
        with output_path.open(encoding="utf-8", newline="") as output:
            reader = csv.DictReader(output)
            rows = list(reader)

        self.assertEqual(reader.fieldnames, ["id", "modulo", "nome_da_feature", "action", "registro_padrao"])
        self.assertEqual(result["record_count"], 1)
        self.assertEqual(result["model"], "local-model")
        self.assertRegex(
            result["file_name"],
            rf"^{re.escape(self.root.name)}_\d{{8}}_\d{{6}}(?:_\d+)?\.csv$",
        )
        self.assertTrue(result["output_path"].endswith(result["file_name"]))
        self.assertIn("file_size_bytes", result)
        self.assertIn("columns", result)
        self.assertEqual(result["columns"], ["id", "modulo", "nome_da_feature", "action", "registro_padrao"])
        self.assertEqual(rows[0]["id"], "1")
        self.assertEqual(rows[0]["modulo"], "src")
        self.assertEqual(rows[0]["nome_da_feature"], "Login")
        self.assertEqual(
            rows[0]["registro_padrao"],
            'nome da feature: Login Action:"Como usuário, quero entrar para acessar minha conta."',
        )
        with app_module.GENERATION_LOG_PATH.open(encoding="utf-8", newline="") as log:
            history = list(csv.DictReader(log))
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["repository"], str(self.root))

    def test_history_marks_missing_repository_directories(self):
        app_module.append_generation_log({
            "repository": str(self.root),
            "status": "ok",
        })
        app_module.append_generation_log({
            "repository": str(self.root / "deleted-repository"),
            "status": "ok",
        })

        with urlopen(f"{self.base_url}/api/history") as response:
            entries = json.loads(response.read())["entries"]

        self.assertEqual(
            [entry["repository_exists"] for entry in entries],
            [True, False],
        )

    def test_generation_logs_are_copied_to_repository_specific_files(self):
        repository_one = self.root / "first" / "shop"
        repository_two = self.root / "second" / "shop"
        repository_one.mkdir(parents=True)
        repository_two.mkdir(parents=True)

        app_module.append_generation_log({
            "repository": str(repository_one),
            "timestamp": "2026-01-01 10:00:00",
            "output_file": "first.csv",
            "status": "ok",
        })
        app_module.append_generation_log({
            "repository": str(repository_two),
            "timestamp": "2026-01-02 10:00:00",
            "output_file": "second.csv",
            "status": "ok",
        })
        app_module.append_generation_log({
            "repository": str(repository_one),
            "timestamp": "2026-01-03 10:00:00",
            "output_file": "third.csv",
            "status": "ok",
        })

        log_one = app_module.repository_log_path_for(repository_one)
        log_two = app_module.repository_log_path_for(repository_two)
        self.assertNotEqual(log_one, log_two)
        self.assertIn("shop_", log_one.name)
        with log_one.open(encoding="utf-8", newline="") as log_file:
            rows_one = list(csv.DictReader(log_file))
        with log_two.open(encoding="utf-8", newline="") as log_file:
            rows_two = list(csv.DictReader(log_file))
        self.assertEqual([row["output_file"] for row in rows_one], ["first.csv", "third.csv"])
        self.assertEqual([row["output_file"] for row in rows_two], ["second.csv"])

    def test_latest_dataset_endpoint_reads_most_recent_csv_from_selected_folder(self):
        output_dir = self.root / "custom-datasets"
        output_dir.mkdir()
        older_csv = output_dir / "older.csv"
        latest_csv = output_dir / "latest.csv"
        older_csv.write_text("id,action\n1,old\n", encoding="utf-8")
        os.utime(older_csv, (1, 1))
        latest_csv.write_text("id,action\n2,new\n", encoding="utf-8")

        query = urlencode({"output_dir": str(output_dir)})
        with urlopen(f"{self.base_url}/api/dataset/latest?{query}") as response:
            result = json.loads(response.read())

        self.assertEqual(result["file_name"], "latest.csv")
        self.assertEqual(result["file_path"], str(latest_csv.resolve()))
        self.assertEqual(result["content"], "id,action\n2,new\n")

    def test_history_normalizes_legacy_and_current_log_rows(self):
        legacy_entry = {
            "timestamp": "2026-01-01 10:00:00",
            "repository": str(self.root),
            "engine": "ollama",
            "model": "legacy-model",
            "stories_created": "3",
            "modules_processed": "2",
            "modules_skipped": "1",
            "elapsed_seconds": "20",
            "file_size_bytes": "300",
            "output_file": "legacy.csv",
            "status": "ok",
        }
        current_entry = {
            "timestamp": "2026-01-02 10:00:00",
            "repository": str(self.root),
            "engine": "ollama-four-layer",
            "model": "current-model",
            "story_language": "both",
            "stories_created": "8",
            "modules_processed": "5",
            "modules_skipped": "2",
            "elapsed_seconds": "40",
            "file_size_bytes": "800",
            "output_file": "current.csv",
            "status": "ok",
        }
        previous_entry = {
            **current_entry,
            "timestamp": "2026-01-03 10:00:00",
            "stories_created": "6",
            "output_file": "previous.csv",
        }
        app_module.GENERATION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with app_module.GENERATION_LOG_PATH.open(
            "w", encoding="utf-8", newline=""
        ) as log:
            writer = csv.writer(log, lineterminator="\n")
            writer.writerow(app_module.LEGACY_GENERATION_LOG_FIELDS)
            writer.writerow([
                legacy_entry.get(field, "")
                for field in app_module.LEGACY_GENERATION_LOG_FIELDS
            ])
            writer.writerow([
                previous_entry.get(field, "")
                for field in app_module.PREVIOUS_GENERATION_LOG_FIELDS
            ])
            writer.writerow([
                current_entry.get(field, "")
                for field in app_module.GENERATION_LOG_FIELDS
            ])

        with urlopen(f"{self.base_url}/api/history") as response:
            entries = json.loads(response.read())["entries"]

        self.assertEqual(entries[0]["story_language"], "")
        self.assertEqual(entries[0]["stories_created"], "3")
        self.assertEqual(entries[0]["status"], "ok")
        self.assertEqual(entries[1]["story_language"], "both")
        self.assertEqual(entries[1]["stories_created"], "6")
        self.assertEqual(entries[1]["stories_created_en"], "")
        self.assertEqual(entries[1]["stories_created_pt_br"], "")
        self.assertEqual(entries[1]["status"], "ok")
        self.assertEqual(entries[2]["story_language"], "both")
        self.assertEqual(entries[2]["stories_created"], "8")
        self.assertEqual(entries[2]["status"], "ok")

        app_module.append_generation_log({
            "timestamp": "2026-01-03 10:00:00",
            "repository": str(self.root),
            "status": "ok",
        })
        with app_module.GENERATION_LOG_PATH.open(
            encoding="utf-8", newline=""
        ) as log:
            normalized = list(csv.reader(log))
        self.assertEqual(normalized[0], list(app_module.GENERATION_LOG_FIELDS))
        self.assertTrue(all(
            len(row) == len(app_module.GENERATION_LOG_FIELDS)
            for row in normalized[1:]
        ))

    def test_extract_module_features_accepts_single_object_with_schema(self):
        response = {
            "response": json.dumps(
                {
                    "nome_da_feature": "Adicionar produto",
                    "action": "Como cliente, quero adicionar produto ao carrinho.",
                }
            )
        }

        with patch("app.request_ollama_json", return_value=response) as request:
            features = app_module.extract_module_features(
                "http://localhost:11434",
                "local-model",
                "carrinho",
                "def add_item(): pass",
            )

        self.assertEqual(
            features,
            [
                {
                    "nome_da_feature": "Adicionar produto",
                    "action": "Como cliente, quero adicionar produto ao carrinho.",
                }
            ],
        )
        self.assertEqual(request.call_args.args[2]["format"], app_module.FEATURES_JSON_SCHEMA)

    def test_generate_reports_when_ollama_is_unavailable(self):
        with patch("app.urlopen", side_effect=URLError("connection refused")):
            with self.assertRaises(HTTPError) as error:
                self._request_json("/api/generate", {"root": str(self.root)})

        self.assertEqual(error.exception.code, 503)
        self.assertIn("Ollama is not accessible", json.loads(error.exception.read())["error"])

    def test_select_directory_returns_selected_path(self):
        with patch("app.select_directory", return_value=str(self.root)) as picker:
            with self._request_json("/api/select-directory", {"initial_dir": str(self.root)}) as response:
                result = json.loads(response.read())

        self.assertEqual(result, {"cancelled": False, "path": str(self.root), "exists": True})
        picker.assert_called_once_with(str(self.root))

    def test_select_directory_rejects_nonexistent_selected_path(self):
        with patch("app.select_directory", return_value=str(self.root / "missing")):
            with self.assertRaises(HTTPError) as error:
                self._request_json("/api/select-directory", {})

        self.assertEqual(error.exception.code, 400)
        self.assertIn("does not exist", json.loads(error.exception.read())["error"])

    def test_select_directory_returns_cancelled_when_no_folder_chosen(self):
        with patch("app.select_directory", return_value=None) as picker:
            with self._request_json("/api/select-directory", {}) as response:
                result = json.loads(response.read())

        self.assertEqual(result, {"cancelled": True, "path": None})
        picker.assert_called_once_with(str(app_module.PROJECT_DIR))

    def test_select_directory_reports_error_when_dialog_fails(self):
        with patch("app.select_directory", side_effect=RuntimeError("Folder picker unavailable.")):
            with self.assertRaises(HTTPError) as error:
                self._request_json("/api/select-directory", {})

        self.assertEqual(error.exception.code, 500)
        self.assertIn("Folder picker unavailable", json.loads(error.exception.read())["error"])


if __name__ == "__main__":
    unittest.main()
