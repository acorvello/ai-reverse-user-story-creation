import csv
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import pipeline
from pipeline import (
    DEFAULT_LAYER_PROMPTS,
    execute_layer,
    load_pipeline_state,
    state_path_for,
)
from scanner import ScanConfig


SOURCE_CODE = '''def create_order(quantity):
    if quantity < 1:
        raise ValueError("Quantity must be at least 1")
    if quantity > 99:
        raise ValueError("Quantity exceeds the limit")
    if not is_active(quantity):
        raise RuntimeError("Order is not active")
    return process_order(quantity)

def validate_quantity(quantity):
    if quantity < 1:
        return False
    return True

def is_active(quantity):
    return quantity > 0
'''


class LayerPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.root = self.base / "repository"
        self.root.mkdir()
        (self.root / "orders.py").write_text(SOURCE_CODE, encoding="utf-8")
        self.output_dir = self.base / "output"
        self.output_dir.mkdir()
        self.state_file = state_path_for(self.root, self.output_dir)
        self.state = load_pipeline_state(self.state_file, self.root)
        self.cancelled = threading.Event()

    def tearDown(self):
        self.temporary.cleanup()

    def test_story_detail_validation_ignores_apostrophes_in_contractions(self):
        specification = (
            "The user's last login IP is saved using the 'saveLastLoginIp' "
            "method and sent to the '/rest/saveLoginIp' endpoint."
        )
        story = (
            "As a user, I want my last login IP saved using the "
            "'saveLastLoginIp' method and the '/rest/saveLoginIp' endpoint."
        )

        self.assertTrue(pipeline._numbers_and_quotes_preserved(specification, story))

    def _execute(self, layer, update=None, model=None, prompt=None, story_language="en"):
        return execute_layer(
            layer,
            self.root,
            self.output_dir,
            ScanConfig(),
            "http://localhost:11434",
            model or {2: "technical-model", 3: "story-model", 4: "persona-model"}.get(layer, ""),
            prompt or DEFAULT_LAYER_PROMPTS.get(str(layer), ""),
            self.state,
            update or (lambda state: None),
            self.cancelled,
            story_language=story_language,
        )

    def _prepare_layer_three(self, rule_count=1):
        self._execute(1)
        self.state["layers"]["1"].update({
            "status": "completed",
            "report": {"modules_correlated": 1},
        })
        self.state["layers"]["2"].update({
            "status": "completed",
            "report": {"rules_approved": rule_count},
        })
        rules = [
            {
                "radical_origem": "Orders",
                "modulo": "Orders",
                "papel_arquitetural": "backend",
                "arquivo_origem": "orders.py",
                "nome_da_feature": f"Order rule {index + 1}",
                "especificacao_tecnica": (
                    "The order amount must be positive."
                    if index == 0
                    else "The order status must be active."
                ),
                "evidencia_codigo": "if quantity < 1:",
            }
            for index in range(rule_count)
        ]
        workspace = pipeline.repository_workspace(self.root, self.output_dir)
        pipeline._write_csv(
            pipeline._checkpoint_path(workspace, 2), pipeline.RULE_FIELDS, rules
        )
        return workspace

    def test_layer_one_can_resume_from_saved_partial_checkpoint(self):
        self.cancelled.set()
        result = self._execute(1)

        self.assertEqual(self.state["layers"]["1"]["status"], "paused")
        self.assertTrue(result["status"] == "paused")
        partial = self.state_file.parent / f"{self.root.name}_cp_camada1_state.json"
        self.assertTrue(partial.is_file())

        self.cancelled.clear()
        resumed = self._execute(1)

        self.assertFalse(resumed.get("status") == "paused")
        self.assertEqual(self.state["layers"]["1"]["status"], "completed")
        self.assertGreater(self.state["layers"]["1"]["report"]["modules_correlated"], 0)
        checkpoint = self.state_file.parent / f"{self.root.name}_cp_camada1_modulos.json"
        self.assertTrue(checkpoint.is_file())

    def test_layers_two_to_four_validate_and_export_the_pipeline(self):
        self._execute(1)
        self.assertEqual(
            self.state["layers"]["1"]["progress"],
            self.state["layers"]["1"]["total"],
        )
        model_responses = [
            {
                "dominio_funcional": "Pedidos",
                "inventario_logico": ["Quantidade mínima deve ser 1."],
                "regras_extraidas": [
                    {
                        "nome_da_feature": "Validar quantidade",
                        "especificacao_tecnica": "A quantidade deve ser pelo menos 1.",
                        "evidencia_codigo": 'raise ValueError("Quantity must be at least 1")',
                    },
                    {
                        "nome_da_feature": "Invented rule",
                        "especificacao_tecnica": "Invented.",
                        "evidencia_codigo": "This evidence is not in the repository.",
                    },
                ],
            },
            {
                "resultados": [
                    {
                        "id_lote": 1,
                        "user_story_base": (
                            "Como cliente, quero rejeitar quantidade abaixo de 1 "
                            "para evitar um pedido inválido."
                        ),
                    }
                ]
            },
            {
                "variacao_po_agil": "Quero evitar pedidos com quantidade abaixo de 1.",
                "variacao_qa_borda": (
                    "Como cliente, quero solicitar o pedido. Se a quantidade for "
                    "abaixo de 1, a interface exibe um alerta claro."
                ),
                "variacao_po_subjetivo": (
                    "Como cliente, quero impedir quantidade abaixo de 1. "
                    "A experiência deve ser intuitiva."
                ),
            },
        ]
        with patch("pipeline._request_model", side_effect=model_responses):
            self._execute(2)
            self._execute(3)
            story_checkpoint = pipeline._checkpoint_path(
                pipeline.repository_workspace(self.root, self.output_dir), 3
            )
            story_rows = pipeline._read_csv(story_checkpoint, pipeline.STORY_FIELDS)
            long_module_name = (
                "The domain functional refers to the specific set of tasks or "
                "processes that the software is designed to perform. "
            ) * 8
            for story_row in story_rows:
                story_row["modulo"] = long_module_name
            pipeline._write_csv(story_checkpoint, pipeline.STORY_FIELDS, story_rows)
            self._execute(4)

        self.assertEqual(self.state["layers"]["2"]["report"]["rules_approved"], 1)
        self.assertEqual(self.state["layers"]["2"]["report"]["hallucinations_rejected"], 1)
        self.assertEqual(
            self.state["layers"]["2"]["report"]["logical_inventory_items"],
            1,
        )
        self.assertEqual(len(self.state["layers"]["2"]["report"]["samples"]), 1)
        self.assertEqual(self.state["layers"]["3"]["report"]["base_stories"], 1)
        self.assertEqual(self.state["layers"]["3"]["report"]["micro_batches"], 1)
        self.assertEqual(self.state["layers"]["3"]["report"]["fallback_calls"], 0)
        final_report = self.state["layers"]["4"]["report"]
        self.assertEqual(
            self.state["layers"]["4"]["progress"],
            self.state["layers"]["4"]["total"],
        )
        self.assertGreaterEqual(final_report["final_stories"], 2)
        self.assertGreater(final_report["expansion_factor"], 1)
        self.assertIn("pipeline_performance", final_report)
        self.assertEqual(len(final_report["samples"]), 1)
        self.assertTrue(Path(final_report["output_path"]).is_file())
        self.assertNotIn("portal_path", final_report)
        self.assertFalse(list(self.output_dir.glob("portal_*")))
        with Path(final_report["output_path"]).open(encoding="utf-8", newline="") as output:
            rows = list(csv.DictReader(output))
        self.assertEqual(rows[0]["id"], "1")
        self.assertEqual(rows[0]["modulo"], long_module_name)
        self.assertIn("origem_dado", rows[0])

    def test_bilingual_layer_four_exports_locale_specific_datasets(self):
        self._prepare_layer_three()
        model_responses = [
            {
                "resultados": [{
                    "id_lote": 1,
                    "user_story_base": "As a customer, I want a positive order amount.",
                }]
            },
            {
                "resultados": [{
                    "id_lote": 1,
                    "user_story_base": "Como cliente, quero que o valor do pedido seja positivo.",
                }]
            },
            {
                "variacao_po_agil": "As a customer, I want only positive amounts accepted.",
                "variacao_qa_borda": "If the amount is negative, the form shows an error.",
                "variacao_po_subjetivo": "As a customer, I want positive amounts. The flow is fast.",
            },
            {
                "variacao_po_agil": "Como cliente, quero aceitar apenas valores positivos.",
                "variacao_qa_borda": "Se o valor for negativo, o formulário exibe um erro.",
                "variacao_po_subjetivo": (
                    "Como cliente, quero valores positivos. A experiência é intuitiva."
                ),
            },
        ]
        with patch("pipeline._request_model", side_effect=model_responses):
            self._execute(3, story_language="both")
            self._execute(4, story_language="both")

        layer_three_report = self.state["layers"]["3"]["report"]
        self.assertEqual(layer_three_report["language_counts"], {"en": 1, "pt-BR": 1})
        report = self.state["layers"]["4"]["report"]
        self.assertEqual(report["language_counts"], {"en": 4, "pt-BR": 4})
        self.assertEqual([output["language"] for output in report["outputs"]], ["en", "pt-BR"])
        self.assertEqual(
            [output["final_stories"] for output in report["outputs"]],
            [4, 4],
        )
        self.assertRegex(report["outputs"][0]["file_name"], r"_EN\.csv$")
        self.assertRegex(report["outputs"][1]["file_name"], r"_PT-BR\.csv$")

        for output in report["outputs"]:
            with Path(output["output_path"]).open(encoding="utf-8", newline="") as dataset:
                rows = list(csv.DictReader(dataset))
            self.assertEqual(len(rows), 4)
            self.assertEqual({row["language"] for row in rows}, {output["language"]})
            self.assertEqual([row["id"] for row in rows], ["1", "2", "3", "4"])

    def test_layer_state_is_persisted_and_loaded(self):
        self.state["layers"]["1"]["status"] = "completed"
        self.state["layers"]["1"]["report"] = {"modules_correlated": 2}

        pipeline.save_pipeline_state(self.state_file, self.state)
        loaded = load_pipeline_state(self.state_file, self.root)

        self.assertEqual(loaded["layers"]["1"]["status"], "completed")
        self.assertEqual(loaded["layers"]["1"]["report"]["modules_correlated"], 2)
        self.assertEqual(json.loads(self.state_file.read_text(encoding="utf-8"))["root"], str(self.root))

    def test_checkpoints_are_isolated_for_same_named_repositories(self):
        other_root = self.base / "other" / self.root.name
        other_root.mkdir(parents=True)

        other_state_path = state_path_for(other_root, self.output_dir)

        self.assertNotEqual(other_state_path, self.state_file)

    def test_resuming_with_a_new_model_preserves_completed_units(self):
        (self.root / "customers.py").write_text(
            """def register_customer(email, age, status):
    if not email:
        raise ValueError("Email is required")
    return save_customer(email, age, status)

def is_verified(email):
    return email.endswith("@example.com")

def save_customer(email, age, status):
    return {"email": email, "age": age, "status": status}

def customer_label(first_name, last_name):
    return f"{first_name} {last_name}".strip()

def customer_status_is_allowed(status):
    return status in {"active", "pending"}
""",
            encoding="utf-8",
        )
        self._execute(1)

        def stop_after_first_module(state):
            if state["layers"]["2"].get("progress") == 1:
                self.cancelled.set()

        first_result = {
            "dominio_funcional": "Pedidos",
            "inventario_logico": ["Quantidade deve ser maior que zero."],
            "regras_extraidas": [
                {
                    "nome_da_feature": "Validar quantidade",
                    "especificacao_tecnica": "A quantidade deve ser pelo menos 1.",
                    "evidencia_codigo": 'raise ValueError("Quantity must be at least 1")',
                }
            ],
        }
        with patch("pipeline._request_model", return_value=first_result) as request_model:
            paused = self._execute(2, update=stop_after_first_module, model="first-model")

        self.assertEqual(paused["status"], "paused")
        self.assertEqual(request_model.call_count, 1)
        preserved_checkpoint = (
            self.state_file.parent / f"{self.root.name}_cp_camada2_regras.csv"
        ).read_text(encoding="utf-8")

        self.cancelled.clear()
        second_result = {
            "dominio_funcional": "Clientes",
            "inventario_logico": [],
            "regras_extraidas": [
                {
                    "nome_da_feature": "Validar cliente",
                    "especificacao_tecnica": "O cliente deve ser validado.",
                    "evidencia_codigo": "def register_customer(email, age, status):",
                }
            ],
        }
        with patch("pipeline._request_model", return_value=second_result) as request_model:
            self._execute(2, model="second-model")

        self.assertEqual(request_model.call_count, 1)
        report = self.state["layers"]["2"]["report"]
        self.assertEqual(report["models_used"], ["first-model", "second-model"])
        self.assertEqual(
            [run["units_completed_at_start"] for run in report["model_runs"]],
            [0, 1],
        )
        self.assertIn("Validar quantidade", preserved_checkpoint)
        final_checkpoint = (
            self.state_file.parent / f"{self.root.name}_cp_camada2_regras.csv"
        ).read_text(encoding="utf-8")
        self.assertIn("Validar quantidade", final_checkpoint)
        self.assertIn("Validar cliente", final_checkpoint)

    def test_layer_three_fallback_spells_out_quoted_identifiers_and_endpoints(self):
        source_line = '    return "saveLastLoginIp /rest/saveLoginIp"'
        with (self.root / "orders.py").open("a", encoding="utf-8") as source:
            source.write(f"\ndef save_last_login_ip():\n{source_line}\n")
        self._execute(1)

        rule = {
            "nome_da_feature": "Save Last Login IP",
            "especificacao_tecnica": (
                "The user's last login IP is saved using the 'saveLastLoginIp' "
                "method and sent to the '/rest/saveLoginIp' endpoint."
            ),
            "evidencia_codigo": source_line,
        }
        layer_two_response = {
            "dominio_funcional": "User",
            "inventario_logico": [],
            "regras_extraidas": [rule],
        }
        with patch("pipeline._request_model", return_value=layer_two_response):
            self._execute(2)

        responses = [
            {"resultados": [{"id_lote": 1, "user_story_base": "A story without details."}]},
            {
                "resultados": [{
                    "id_lote": 1,
                    "user_story_base": (
                        "As a user, I want my last login IP saved using the "
                        "'saveLastLoginIp' method and the '/rest/saveLoginIp' endpoint."
                    ),
                }]
            },
        ]
        with patch("pipeline._request_model", side_effect=responses) as request_model:
            self._execute(3)

        fallback_prompt = request_model.call_args_list[1].args[2]
        self.assertIn("'saveLastLoginIp'", fallback_prompt)
        self.assertIn("'/rest/saveLoginIp'", fallback_prompt)
        self.assertEqual(self.state["layers"]["3"]["report"]["fallback_calls"], 1)

    def test_layer_three_retries_malformed_model_json_with_a_corrective_prompt(self):
        self._prepare_layer_three()
        story = "As a customer, I want my order amount validated."
        with patch(
            "pipeline._request_model",
            side_effect=[
                pipeline.InvalidModelJSONError("Model 'story-model' returned invalid JSON."),
                {"resultados": [{"id_lote": 1, "user_story_base": story}]},
            ],
        ) as request_model:
            self._execute(3)

        self.assertEqual(request_model.call_count, 2)
        corrective_prompt = request_model.call_args_list[1].args[2]
        self.assertIn("Return only a valid JSON object", corrective_prompt)
        self.assertIn("Schema:", corrective_prompt)
        self.assertEqual(self.state["layers"]["3"]["report"]["base_stories"], 1)
        self.assertEqual(self.state["layers"]["3"]["report"]["fallback_calls"], 0)

    def test_layer_three_splits_batches_after_corrective_json_retry_fails(self):
        self._prepare_layer_three(rule_count=5)

        def story(batch_id, rule_number):
            return {
                "id_lote": batch_id,
                "user_story_base": (
                    f"As a customer, I want Order rule {rule_number} handled."
                ),
            }

        with patch(
            "pipeline._request_model",
            side_effect=[
                pipeline.InvalidModelJSONError("Model 'story-model' returned invalid JSON."),
                pipeline.InvalidModelJSONError("Model 'story-model' returned invalid JSON."),
                pipeline.InvalidModelJSONError("Model 'story-model' returned invalid JSON."),
                pipeline.InvalidModelJSONError("Model 'story-model' returned invalid JSON."),
                {"resultados": [story(1, 1)]},
                {"resultados": [story(1, 2)]},
                pipeline.InvalidModelJSONError("Model 'story-model' returned invalid JSON."),
                pipeline.InvalidModelJSONError("Model 'story-model' returned invalid JSON."),
                {"resultados": [story(1, 3)]},
                {"resultados": [story(1, 4), story(2, 5)]},
            ],
        ) as request_model:
            self._execute(3)

        self.assertEqual(request_model.call_count, 10)
        self.assertIn("Order rule 1", request_model.call_args_list[4].args[2])
        self.assertNotIn("Order rule 2", request_model.call_args_list[4].args[2])
        self.assertIn("Order rule 2", request_model.call_args_list[5].args[2])
        self.assertIn("Order rule 3", request_model.call_args_list[8].args[2])
        self.assertIn("Order rule 4", request_model.call_args_list[9].args[2])
        self.assertIn("Order rule 5", request_model.call_args_list[9].args[2])
        self.assertEqual(self.state["layers"]["3"]["report"]["base_stories"], 5)
        with pipeline._checkpoint_path(
            pipeline.repository_workspace(self.root, self.output_dir), 3
        ).open(encoding="utf-8", newline="") as saved:
            rows = list(csv.DictReader(saved))
        self.assertEqual(len(rows), 5)
        self.assertEqual(
            {row["action"] for row in rows},
            {
                f"As a customer, I want Order rule {rule} handled."
                for rule in range(1, 6)
            },
        )

    def test_layer_three_does_not_retry_model_connection_errors_as_smaller_batches(self):
        self._prepare_layer_three(rule_count=3)
        with patch(
            "pipeline._request_model",
            side_effect=pipeline.LayerPipelineError(
                "Ollama is not accessible at http://localhost:11434."
            ),
        ) as request_model:
            with self.assertRaises(pipeline.LayerPipelineError) as error:
                self._execute(3)

        request_model.assert_called_once()
        self.assertIn("Ollama is not accessible", str(error.exception))

    def test_layer_three_retains_checkpoint_and_resumes_after_invalid_json_retries(self):
        workspace = self._prepare_layer_three(rule_count=2)
        checkpoint = pipeline._checkpoint_path(workspace, 3)
        metadata_path = pipeline._metadata_path(workspace, 3)
        existing_story = {
            "source_rule_index": 0,
            "modulo": "Orders",
            "papel_arquitetural": "backend",
            "arquivo_origem": "orders.py",
            "nome_da_feature": "Order rule 1",
            "especificacao_tecnica": "The order amount must be positive.",
            "evidencia_codigo": "if quantity < 1:",
            "action": "As a customer, I want my order amount validated.",
            "language": "en",
        }
        pipeline._write_csv(checkpoint, pipeline.STORY_FIELDS, [existing_story])
        pipeline._write_json(metadata_path, {
            "completed": [0],
            "fallback_calls": 0,
            "batches_completed": 1,
        })
        self.state["layers"]["3"].update({
            "status": "error",
            "progress": 1,
            "total": 2,
        })
        invalid_json = pipeline.InvalidModelJSONError(
            "Model 'story-model' returned invalid JSON."
        )

        # All retries fail — rule 2 is skipped, layer completes with 1 story
        with patch(
            "pipeline._request_model",
            side_effect=[invalid_json, invalid_json, invalid_json, invalid_json],
        ) as request_model:
            self._execute(3)

        # 2 calls: initial + corrective retry (batch splits to size 1, then both retries fail)
        self.assertGreaterEqual(request_model.call_count, 2)
        self.assertEqual(self.state["layers"]["3"]["status"], "completed")
        # Only the pre-existing story survives; rule 2 was skipped
        self.assertEqual(self.state["layers"]["3"]["report"]["base_stories"], 1)
        with checkpoint.open(encoding="utf-8", newline="") as saved:
            retained_rows = list(csv.DictReader(saved))
        self.assertEqual(len(retained_rows), 1)
        self.assertEqual(retained_rows[0]["action"], existing_story["action"])

    def test_request_model_classifies_malformed_response_json(self):
        response_body = json.dumps({"response": "not valid JSON"}).encode("utf-8")
        with patch("pipeline.urlopen", return_value=io.BytesIO(response_body)):
            with self.assertRaises(pipeline.InvalidModelJSONError):
                pipeline._request_model(
                    "http://localhost:11434",
                    "story-model",
                    "prompt",
                    {"type": "object"},
                )


if __name__ == "__main__":
    unittest.main()
