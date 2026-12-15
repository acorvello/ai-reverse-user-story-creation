const navigationButtons = Array.from(document.querySelectorAll("[data-page]"));
const pageViews = Array.from(document.querySelectorAll("[data-view]"));
const breadcrumbs = document.querySelector("#breadcrumbs");
const scanForm = document.querySelector("#scan-form");
const repositoryPathInput = document.querySelector("#repository-path");
const repositoryPathStorageKey = "ai-reverse-user-story.repository-path";
const outputDirectoryStorageKey = "ai-reverse-user-story.output-directory";
const selectRepoButton = document.querySelector("#select-repo-button");
const inspectButton = document.querySelector("#inspect-button");
const inspectFeedback = document.querySelector("#inspect-feedback");
const scanFeedback = document.querySelector("#scan-feedback");
const scanStats = document.querySelector("#scan-stats");
const fileTable = document.querySelector("#file-table-wrap");
const fileList = document.querySelector("#file-list");
const emptyState = document.querySelector("#empty-state");
const resultsNext = document.querySelector("#results-next");
const resultCount = document.querySelector("#result-count");
const storiesRoot = document.querySelector("#stories-root");
const storiesFiles = document.querySelector("#stories-files");
const storiesStatusText = document.querySelector("#stories-status-text");
const datasetStats = document.querySelector("#dataset-stats");
const layerWorkflow = document.querySelector("#layer-workflow");
const layerRunButtons = Array.from(document.querySelectorAll(".layer-run-button"));
const cancelLayerButtons = Array.from(document.querySelectorAll(".cancel-layer-button"));
const dsStories = document.querySelector("#ds-stories");
const dsElapsed = document.querySelector("#ds-elapsed");
const dsSize = document.querySelector("#ds-size");
const dsColumns = document.querySelector("#ds-columns");
const dsPath = document.querySelector("#ds-path");
const outputDirInput = document.querySelector("#output-dir-input");
const selectOutputDirButton = document.querySelector("#select-output-dir-button");
const outputDirFeedback = document.querySelector("#output-dir-feedback");
const historyTableWrap = document.querySelector("#history-table-wrap");
const historyTbody = document.querySelector("#history-tbody");
const historyEmpty = document.querySelector("#history-empty");
const historyRefresh = document.querySelector("#history-refresh");
const historyFeedback = document.querySelector("#history-feedback");
const historyStatusFilter = document.querySelector("#history-status-filter");
const datasetCsvInput = document.querySelector("#dataset-csv-file");
const datasetSummary = document.querySelector("#dataset-summary");
const datasetFileName = document.querySelector("#dataset-file-name");
const datasetRecordCount = document.querySelector("#dataset-record-count");
const datasetColumns = document.querySelector("#dataset-columns");
const datasetCardsView = document.querySelector("#dataset-cards-view");
const datasetTableView = document.querySelector("#dataset-table-view");
const datasetRawView = document.querySelector("#dataset-raw-view");
const datasetViewEmpty = document.querySelector("#dataset-view-empty");
const datasetViewFeedback = document.querySelector("#dataset-view-feedback");
const datasetViewButtons = Array.from(document.querySelectorAll("[data-dataset-view]"));
const layerPerformanceTotal = document.querySelector("#layer-performance-total");
const layerPerformanceSource = document.querySelector("#layer-performance-source");
const layerPerformanceTableWrap = document.querySelector("#layer-performance-table-wrap");
const layerPerformanceTbody = document.querySelector("#layer-performance-tbody");
const layerPerformanceEmpty = document.querySelector("#layer-performance-empty");
const runSelector = document.querySelector("#run-selector");
const runSelectorWrap = document.querySelector("#run-selector-wrap");
const datasetPanel = document.querySelector("#dataset-panel");
const datasetFeedback = document.querySelector("#dataset-feedback");
const settingsForm = document.querySelector("#settings-form");
const settingsTabs = Array.from(document.querySelectorAll("[data-settings-tab]"));
const settingsPanels = Array.from(document.querySelectorAll("[data-settings-panel]"));
const settingsFeedback = document.querySelector("#settings-feedback");
const settingsSaveButton = document.querySelector("#settings-save");
const ollamaBaseUrlInput = document.querySelector("#ollama-base-url");
const ollamaModelSelect = document.querySelector("#ollama-model");
const ollamaTestButton = document.querySelector("#ollama-test");
const ollamaFeedback = document.querySelector("#ollama-feedback");
const ollamaStatus = document.querySelector("#ollama-status");
const ollamaStatusText = document.querySelector("#ollama-status-text");
const generationPromptTextarea = document.querySelector("#generation-prompt");
const layerSettingsModelSelects = {
  2: document.querySelector("#settings-layer-model-2"),
  3: document.querySelector("#settings-layer-model-3"),
  4: document.querySelector("#settings-layer-model-4"),
};
const layerPromptTextareas = {
  2: document.querySelector("#settings-layer-prompt-2"),
  3: document.querySelector("#settings-layer-prompt-3"),
  4: document.querySelector("#settings-layer-prompt-4"),
};
let layerStatusPoller = null;
let layerStatusScope = "";
let layerStatusRequestPending = false;
let queuedLayerStatusRoot = "";
let layerPromptDefaults = {};
let installedOllamaModels = [];
let cancelRequested = false;
let layerStartPending = false;
let datasetCsvText = "";
let datasetCsvHeaders = [];
let datasetCsvRows = [];
let activeDatasetView = "cards";
let layerStatisticsRequest = 0;
let allHistoryEntries = [];

repositoryPathInput.value = window.localStorage.getItem(repositoryPathStorageKey) || "";

function applyTheme(theme) {
  document.documentElement.classList.remove("theme-light", "theme-dark");
  if (theme === "dark") document.documentElement.classList.add("theme-dark");
  else if (theme === "light") document.documentElement.classList.add("theme-light");
  const select = document.querySelector("#ui-theme");
  if (select) select.value = theme || "system";
}

const pageTrails = {
  overview: ["Overview"],
  analyze: ["Overview", "Analyze Repository"],
  "create-stories": ["Overview", "Analyze Repository", "Create User Stories"],
  dataset: ["Overview", "Analyze Repository", "Create User Stories", "Dataset Visualization"],
  history: ["Overview", "Analyze Repository", "Create User Stories", "Analysis History"],
  settings: ["Overview", "Settings"],
};

function renderBreadcrumbs(page) {
  const trail = pageTrails[page] || ["Overview"];
  breadcrumbs.replaceChildren();
  trail.forEach((label, index) => {
    if (index > 0) {
      const separator = document.createElement("span");
      separator.className = "breadcrumb-separator";
      separator.setAttribute("aria-hidden", "true");
      separator.textContent = "›";
      breadcrumbs.append(separator);
    }
    const item = document.createElement("span");
    item.textContent = label;
    if (index === trail.length - 1) {
      item.className = "breadcrumb-current";
    }
    breadcrumbs.append(item);
  });
}

function setPage(page) {
  pageViews.forEach((view) => {
    view.hidden = view.dataset.view !== page;
  });
  navigationButtons.forEach((button) => {
    const active = button.dataset.page === page;
    button.classList.toggle("active", active);
    if (active) {
      button.setAttribute("aria-current", "page");
    } else {
      button.removeAttribute("aria-current");
    }
  });
  renderBreadcrumbs(page);
  if (page === "dataset") loadLatestDatasetFromOutputDir();
  if (page === "history") {
    loadHistory();
  }
  if (page === "create-stories" && !datasetPanel.hidden) {
    refreshLayerStatus(repositoryPathInput.value.trim());
  }
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatElapsed(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainder = seconds % 60;
  if (hours > 0) return `${hours}h ${minutes}min ${remainder}s`;
  if (minutes > 0) return remainder === 0 ? `${minutes}min` : `${minutes}min ${remainder}s`;
  return `${remainder}s`;
}

function makeCell(value) {
  const cell = document.createElement("td");
  cell.textContent = value;
  return cell;
}

function setEmptyState(title, description) {
  emptyState.querySelector("strong").textContent = title;
  emptyState.querySelector("span:last-of-type").textContent = description;
}

function renderScan(result) {
  document.querySelector("#overview-date").textContent = new Date().toLocaleString("en-US");
  document.querySelector("#overview-files").textContent =
    `${result.file_count} ${result.file_count === 1 ? "file" : "files"}`;
  const rootSummary = document.querySelector("#overview-root");
  rootSummary.textContent = result.root;
  rootSummary.title = result.root;

  document.querySelector("#stat-files").textContent = result.file_count.toLocaleString("en-US");
  document.querySelector("#stat-extensions").textContent =
    Object.keys(result.extensions).length.toLocaleString("en-US");
  document.querySelector("#stat-size").textContent = formatBytes(result.total_size_bytes);
  scanStats.hidden = false;
  resultCount.textContent =
    `${result.file_count.toLocaleString("en-US")} ${result.file_count === 1 ? "file" : "files"}`;

  fileList.replaceChildren();
  result.files.forEach((file) => {
    const row = document.createElement("tr");
    row.append(makeCell(file.path), makeCell(file.extension), makeCell(formatBytes(file.size_bytes)));
    fileList.append(row);
  });

  fileTable.hidden = result.files.length === 0;
  resultsNext.hidden = result.files.length === 0;
  datasetPanel.hidden = result.file_count === 0;
  layerWorkflow.hidden = result.file_count === 0;
  datasetStats.hidden = true;
  datasetFeedback.className = "";
  datasetFeedback.textContent =
    "Each completed layer saves a checkpoint and displays a report before continuing.";
  emptyState.hidden = result.files.length > 0;
  storiesRoot.textContent = result.root;
  storiesRoot.title = result.root;
  storiesFiles.textContent =
    `${result.file_count} ${result.file_count === 1 ? "file" : "files"}`;
  storiesStatusText.textContent = result.file_count > 0
    ? `Repository ready with ${result.file_count} ${result.file_count === 1 ? "compatible file" : "compatible files"} for four-layer processing.`
    : "No compatible files were found in this repository.";
  if (result.files.length === 0) {
    setEmptyState(
      "No compatible files found",
      "The folder was read, but it contains no files recognized by the scanner.",
    );
  }
  if (result.file_count > 0) refreshLayerStatus(result.root);

}

async function loadHistory() {
  historyFeedback.className = "form-feedback";
  historyFeedback.textContent = "Loading...";
  historyRefresh.disabled = true;
  try {
    const response = await fetch("/api/history");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not load history.");
    const filterVal = historyStatusFilter ? historyStatusFilter.value : "";
    const entries = data.entries
      .filter((e) => !filterVal || e.status === filterVal)
      .reverse();
    allHistoryEntries = data.entries.slice().reverse();
    historyTbody.replaceChildren();
    historyTableWrap.hidden = entries.length === 0;
    historyEmpty.hidden = entries.length > 0;
    historyFeedback.textContent = entries.length > 0
      ? `${entries.length} record(s) found.`
      : "";
    entries.forEach((e) => {
      const tr = document.createElement("tr");
      tr.className = "history-select-row";
      tr.tabIndex = 0;
      tr.setAttribute(
        "aria-label",
        `Load layer statistics for ${e.repository || "this repository"}`
          + (e.repository_exists ? "" : " (repository folder unavailable)"),
      );
      const selectRun = () => {
        historyTbody.querySelectorAll(".history-select-row.is-selected")
          .forEach((selectedRow) => selectedRow.classList.remove("is-selected"));
        tr.classList.add("is-selected");
        const entryRuns = allHistoryEntries.filter(
          (h) => h.repository === e.repository && h.snapshot_path,
        );
        if (entryRuns.length > 0) {
          populateRunSelector(e.repository, e.repository_exists);
        } else {
          runSelectorWrap.hidden = true;
          loadLayerStatistics(e.repository, e.repository_exists);
        }
      };
      tr.addEventListener("click", selectRun);
      tr.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          selectRun();
        }
      });
      const statusClass = e.status === "ok" ? "history-status-ok"
        : e.status === "cancelled" ? "history-status-cancelled"
        : "history-status-error";
      const storyCount = e.stories_created_en || e.stories_created_pt_br
        ? `${e.stories_created} (EN: ${e.stories_created_en || 0}; `
          + `PT-BR: ${e.stories_created_pt_br || 0})`
        : e.stories_created;
      [
        e.timestamp,
        e.repository,
        e.model,
        e.story_language || "en",
        storyCount,
        e.modules_processed,
        e.modules_skipped,
        e.elapsed_seconds ? formatElapsed(Number(e.elapsed_seconds)) : "—",
        e.file_size_bytes ? formatBytes(Number(e.file_size_bytes)) : "—",
        e.output_file,
      ].forEach((val, i) => {
        const td = document.createElement("td");
        td.textContent = val ?? "";
        if (i === 1) { td.title = val; td.className = "history-path"; }
        if (i === 8) { td.title = val; td.className = "history-path"; }
        tr.append(td);
      });
      const tdStatus = document.createElement("td");
      tdStatus.textContent = e.status;
      tdStatus.className = statusClass;
      tr.append(tdStatus);
      const tdOpen = document.createElement("td");
      const fileNames = (e.output_file || "").split(";").map((f) => f.trim()).filter(Boolean);
      fileNames.forEach((fileName) => {
        const btn = document.createElement("button");
        btn.className = "button button-secondary history-open-btn";
        btn.textContent = "📂";
        btn.title = `Open ${fileName} in Dataset Visualization`;
        btn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          openHistoryDataset(fileName);
        });
        tdOpen.append(btn);
      });
      tr.append(tdOpen);
      historyTbody.append(tr);
    });
    const latestAvailableEntry = entries.find((entry) => entry.repository_exists);
    if (latestAvailableEntry) {
      await populateRunSelector(latestAvailableEntry.repository, true);
    } else if (entries.length > 0) {
      await populateRunSelector(entries[0].repository, false);
    } else {
      populateRunSelector("", false);
    }
  } catch (error) {
    historyFeedback.className = "form-feedback is-error";
    historyFeedback.textContent = error.message || "Could not load history.";
    historyTableWrap.hidden = true;
    historyEmpty.hidden = false;
  } finally {
    historyRefresh.disabled = false;
  }
}

function parseCsvDocument(text) {
  const records = [];
  let record = [];
  let field = "";
  let quoted = false;
  const source = text.replace(/^\uFEFF/, "");

  for (let index = 0; index < source.length; index += 1) {
    const character = source[index];
    if (quoted) {
      if (character === '"' && source[index + 1] === '"') {
        field += '"';
        index += 1;
      } else if (character === '"') {
        quoted = false;
      } else {
        field += character;
      }
    } else if (character === '"' && field.length === 0) {
      quoted = true;
    } else if (character === ",") {
      record.push(field);
      field = "";
    } else if (character === "\n" || character === "\r") {
      record.push(field);
      if (record.some((value) => value.trim() !== "")) records.push(record);
      record = [];
      field = "";
      if (character === "\r" && source[index + 1] === "\n") index += 1;
    } else {
      field += character;
    }
  }

  if (quoted) throw new Error("The CSV contains an unclosed quoted field.");
  if (field.length > 0 || record.length > 0) {
    record.push(field);
    if (record.some((value) => value.trim() !== "")) records.push(record);
  }
  if (records.length === 0) throw new Error("The selected CSV has no header row.");

  const headers = records.shift().map((header, index) =>
    header.trim() || `Column ${index + 1}`);
  if (headers.length === 0) throw new Error("The selected CSV has no columns.");
  const rows = records.map((values) =>
    headers.map((_, index) => values[index] || ""));
  return { headers, rows };
}

function renderDatasetVisualization() {
  const hasDataset = datasetCsvHeaders.length > 0;
  datasetSummary.hidden = !hasDataset;
  datasetViewEmpty.hidden = hasDataset;
  datasetCardsView.hidden = !hasDataset || activeDatasetView !== "cards";
  datasetTableView.hidden = !hasDataset || activeDatasetView !== "table";
  datasetRawView.hidden = !hasDataset || activeDatasetView !== "raw";
  datasetViewButtons.forEach((button) => {
    const selected = button.dataset.datasetView === activeDatasetView;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-selected", String(selected));
  });
  if (!hasDataset) return;

  const langIndex = datasetCsvHeaders.findIndex((h) => h.toLowerCase() === "language");
  const detectedLang = langIndex >= 0 && datasetCsvRows.length > 0
    ? (datasetCsvRows[0][langIndex] || "").toLowerCase()
    : "";
  const existingLangBadge = datasetSummary.querySelector(".dataset-lang-badge");
  if (existingLangBadge) existingLangBadge.remove();
  if (detectedLang) {
    const isPtBr = detectedLang === "pt-br";
    const langBadge = document.createElement("span");
    langBadge.textContent = isPtBr ? "🇧🇷 Dataset in Portuguese Brazil" : "🇺🇸 Dataset in English";
    langBadge.className = isPtBr ? "dataset-lang-badge dataset-lang-pt" : "dataset-lang-badge dataset-lang-en";
    datasetFileName.insertAdjacentElement("afterend", langBadge);
  }

  datasetColumns.replaceChildren();
  datasetCsvHeaders.forEach((header) => {
    const badge = document.createElement("span");
    badge.className = "dataset-column-badge";
    badge.textContent = header;
    datasetColumns.append(badge);
  });
  datasetRecordCount.textContent =
    `${datasetCsvRows.length.toLocaleString("en-US")} records`;

  if (activeDatasetView === "cards") {
    datasetCardsView.replaceChildren();
    datasetCsvRows.forEach((values, index) => {
      const record = {};
      datasetCsvHeaders.forEach((header, columnIndex) => {
        record[header] = values[columnIndex];
      });
      const valueFor = (key) => {
        const header = datasetCsvHeaders.find(
          (column) => column.toLowerCase() === key.toLowerCase(),
        );
        return header ? record[header] || "" : "";
      };

      const card = document.createElement("article");
      card.className = "dataset-record-card";
      const rawSection = document.createElement("section");
      rawSection.className = "dataset-raw-section";
      const rawTitle = document.createElement("strong");
      rawTitle.textContent = "RAW DATA";
      const rawContent = document.createElement("pre");
      rawContent.textContent = JSON.stringify(record, null, 2);
      rawSection.append(rawTitle, rawContent);

      const formattedSection = document.createElement("section");
      formattedSection.className = "dataset-formatted-section";
      const formattedHeading = document.createElement("div");
      formattedHeading.className = "dataset-formatted-heading";
      const feature = document.createElement("strong");
      feature.textContent =
        `📝 US #${valueFor("id") || index + 1} — `
        + (valueFor("nome_da_feature") || "Untitled user story");
      formattedHeading.append(feature);
      const module = valueFor("modulo");
      if (module) {
        const moduleBadge = document.createElement("span");
        moduleBadge.textContent = module;
        formattedHeading.append(moduleBadge);
      }
      const action = document.createElement("p");
      action.textContent = valueFor("action") || valueFor("registro_padrao");
      formattedSection.append(formattedHeading, action);
      card.append(rawSection, formattedSection);
      datasetCardsView.append(card);
    });
  } else if (activeDatasetView === "table") {
    const table = document.createElement("table");
    table.className = "file-table dataset-record-table";
    const head = document.createElement("thead");
    const headerRow = document.createElement("tr");
    datasetCsvHeaders.forEach((header) => {
      const cell = document.createElement("th");
      cell.textContent = header;
      headerRow.append(cell);
    });
    head.append(headerRow);
    const body = document.createElement("tbody");
    datasetCsvRows.forEach((values) => {
      const row = document.createElement("tr");
      values.forEach((value, colIndex) => {
        const cell = document.createElement("td");
        const header = datasetCsvHeaders[colIndex] || "";
        cell.textContent = value;
        row.append(cell);
      });
      body.append(row);
    });
    table.append(head, body);
    datasetTableView.replaceChildren(table);
  } else {
    datasetRawView.textContent = datasetCsvText;
  }
}

function displayDatasetCsv(text, fileName, filePath = "") {
  const parsed = parseCsvDocument(text);
  datasetCsvText = text;
  datasetCsvHeaders = parsed.headers;
  datasetCsvRows = parsed.rows;
  datasetFileName.textContent = fileName;
  datasetFileName.title = filePath || fileName;
  renderDatasetVisualization();
}

async function loadDatasetFile(file) {
  datasetViewFeedback.className = "form-feedback";
  datasetViewFeedback.textContent = "Reading CSV...";
  try {
    const text = await file.text();
    displayDatasetCsv(text, file.name);
    datasetViewFeedback.textContent = "";
  } catch (error) {
    datasetViewFeedback.className = "form-feedback is-error";
    datasetViewFeedback.textContent = error.message || "Could not read the selected CSV.";
  }
}

async function loadLatestDatasetFromOutputDir() {
  const outputDirectory = outputDirInput.value.trim();
  const query = new URLSearchParams();
  if (outputDirectory) query.set("output_dir", outputDirectory);
  datasetViewFeedback.className = "form-feedback";
  datasetViewFeedback.textContent = "Loading the latest dataset from the output folder...";
  try {
    const response = await fetch(`/api/dataset/latest?${query.toString()}`);
    const result = await response.json();
    if (response.status === 404) {
      datasetCsvText = "";
      datasetCsvHeaders = [];
      datasetCsvRows = [];
      datasetFileName.textContent = "";
      datasetFileName.title = "";
      renderDatasetVisualization();
      datasetViewFeedback.textContent = "";
      const choose = window.confirm(
        "The current execution has not yet generated the Dataset.\nSelect another Dataset?",
      );
      if (choose) datasetCsvInput.click();
      return;
    }
    if (!response.ok) throw new Error(result.error || "Could not load the latest dataset.");
    displayDatasetCsv(result.content, result.file_name, result.file_path);
    datasetViewFeedback.textContent = `Loaded latest dataset from ${result.file_path}`;
  } catch (error) {
    datasetViewFeedback.className = "form-feedback is-error";
    datasetViewFeedback.textContent =
      error.message || "Could not load the latest dataset from the output folder.";
  }
}

function renderLayerStatistics(state) {
  const layers = state.layers || {};
  const definitions = [
    {
      layer: 1,
      volume: "modules_correlated",
      summary: (report) =>
        `${Number(report.files_scanned || 0).toLocaleString("en-US")} files → `
        + `${Number(report.modules_correlated || 0).toLocaleString("en-US")} modules `
        + `(${Number(report.chars_pruned || 0).toLocaleString("en-US")} chars pruned)`,
      defaultModel: "CPU + TF-IDF",
    },
    {
      layer: 2,
      volume: "rules_approved",
      summary: (report) =>
        `${Number(report.rules_approved || 0).toLocaleString("en-US")} rules `
        + `(${Number(report.hallucinations_rejected || 0).toLocaleString("en-US")} rejected)`,
    },
    {
      layer: 3,
      volume: "base_stories",
      summary: (report) =>
        `${Number(report.base_stories || 0).toLocaleString("en-US")} base stories `
        + `(${Number(report.micro_batches || 0).toLocaleString("en-US")} micro-batches; `
        + `${Number(report.fallback_calls || 0).toLocaleString("en-US")} fallbacks)`,
    },
    {
      layer: 4,
      volume: "final_stories",
      summary: (report) =>
        `${Number(report.final_stories || 0).toLocaleString("en-US")} final records `
        + `(factor ${Number(report.expansion_factor || 0).toLocaleString("en-US")}×; `
        + `${formatBytes(Number(report.file_size_bytes || 0))})`,
    },
  ];
  const reports = definitions.map(({ layer }) => layers[String(layer)]?.report);
  const hasReports = reports.some((report) =>
    report && typeof report === "object" && Object.keys(report).length > 0);
  layerPerformanceTbody.replaceChildren();
  layerPerformanceTableWrap.hidden = !hasReports;
  layerPerformanceEmpty.hidden = hasReports;
  layerPerformanceSource.textContent = state.root
    ? `Latest saved pipeline state for ${state.root}`
    : "";
  if (!hasReports) {
    layerPerformanceTotal.textContent = "";
    layerPerformanceEmpty.textContent = "No saved layer reports are available for this repository.";
    return;
  }

  let totalElapsed = 0;
  definitions.forEach((definition) => {
    const layerState = layers[String(definition.layer)] || {};
    const report = layerState.report && typeof layerState.report === "object"
      ? layerState.report
      : {};
    const elapsed = Number(report.elapsed_seconds || 0);
    totalElapsed += elapsed;

    const row = document.createElement("tr");
    const layerCell = document.createElement("td");
    const status = layerState.status ? ` · ${layerState.status}` : "";
    layerCell.textContent = `Layer ${definition.layer}${status}`;
    const modelCell = document.createElement("td");
    const models = Array.isArray(report.models_used) ? report.models_used : [];
    modelCell.textContent = models.length > 0
      ? models.join(", ")
      : report.model || definition.defaultModel || "—";
    const volumeCell = document.createElement("td");
    volumeCell.textContent = report[definition.volume] === undefined
      ? "—"
      : definition.summary(report);
    const timeCell = document.createElement("td");
    timeCell.textContent = report.elapsed_seconds === undefined
      ? "—"
      : formatElapsed(Math.round(elapsed));
    row.append(layerCell, modelCell, volumeCell, timeCell);
    layerPerformanceTbody.append(row);
  });

  const layerFourReport = layers["4"]?.report || {};
  const performance = layerFourReport.pipeline_performance || {};
  const secondsPerStory = Number(performance.seconds_per_final_story || 0);
  const finalElapsed = Number(performance.total_elapsed_seconds || totalElapsed);
  layerPerformanceTotal.textContent =
    `Total: ${formatElapsed(Math.round(finalElapsed))}`
    + (secondsPerStory > 0 ? ` · ${secondsPerStory}s per final story` : "");
}

async function openHistoryDataset(fileName) {
  const outputDirectory = outputDirInput.value.trim();
  const query = new URLSearchParams({ name: fileName });
  if (outputDirectory) query.set("output_dir", outputDirectory);
  try {
    const response = await fetch(`/api/dataset/file?${query.toString()}`);
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not load the dataset.");
    displayDatasetCsv(result.content, result.file_name, result.file_path);
    datasetViewFeedback.textContent = `Loaded from ${result.file_path}`;
    setPage("dataset");
  } catch (error) {
    historyFeedback.className = "form-feedback is-error";
    historyFeedback.textContent = error.message || "Could not open the dataset.";
  }
}

function renderLogEntryStatistics(entry) {
  layerPerformanceTbody.replaceChildren();
  layerPerformanceTableWrap.hidden = false;
  layerPerformanceEmpty.hidden = true;
  layerPerformanceSource.textContent =
    `Run logged at ${entry.timestamp} · ${entry.repository}`;
  const elapsed = Number(entry.elapsed_seconds || 0);
  layerPerformanceTotal.textContent = elapsed > 0
    ? `Total: ${formatElapsed(Math.round(elapsed))}`
    : "";
  const langLabel = entry.story_language === "pt-BR" ? "PT-BR"
    : entry.story_language === "both" ? "EN + PT-BR"
    : "EN";
  const storyCount = entry.stories_created_en || entry.stories_created_pt_br
    ? `${entry.stories_created} (EN: ${entry.stories_created_en || 0}; PT-BR: ${entry.stories_created_pt_br || 0})`
    : entry.stories_created;
  [
    ["Run timestamp", entry.timestamp],
    ["Engine / model", `${entry.engine} · ${entry.model}`],
    ["Language", langLabel],
    ["Final stories", storyCount],
    ["Modules processed", entry.modules_processed],
    ["Modules skipped", entry.modules_skipped],
    ["Total elapsed", elapsed > 0 ? formatElapsed(Math.round(elapsed)) : "—"],
    ["Output file", entry.output_file],
    ["Status", entry.status],
  ].forEach(([label, value]) => {
    const row = document.createElement("tr");
    const labelCell = document.createElement("td");
    labelCell.textContent = label;
    labelCell.style.color = "var(--muted)";
    const valueCell = document.createElement("td");
    valueCell.textContent = value ?? "—";
    valueCell.colSpan = 3;
    row.append(labelCell, valueCell);
    layerPerformanceTbody.append(row);
  });
}

function populateRunSelector(repository, repositoryExists) {
  if (!runSelectorWrap || !runSelector) return;
  const repoRuns = allHistoryEntries.filter(
    (e) => e.repository === repository && e.snapshot_path,
  );
  runSelector.replaceChildren();
  if (!repository || repoRuns.length === 0) {
    runSelectorWrap.hidden = true;
    return loadLayerStatistics(repository, repositoryExists);
  }
  repoRuns.forEach((e, index) => {
    const option = document.createElement("option");
    const langLabel = e.story_language === "pt-BR" ? " · PT-BR"
      : e.story_language === "en" ? " · EN"
      : e.story_language === "both" ? " · EN + PT-BR"
      : "";
    option.value = e.snapshot_path;
    option.textContent = `${e.timestamp}${langLabel}`;
    if (index === 0) option.selected = true;
    runSelector.append(option);
  });
  runSelectorWrap.hidden = false;
  return loadSnapshotOrStatistics(repoRuns[0], repositoryExists);
}

async function loadSnapshotOrStatistics(entry, repositoryExists) {
  if (entry?.snapshot_path) {
    const requestId = ++layerStatisticsRequest;
    layerPerformanceTbody.replaceChildren();
    layerPerformanceTableWrap.hidden = true;
    layerPerformanceEmpty.hidden = false;
    layerPerformanceSource.textContent = "";
    layerPerformanceTotal.textContent = "";
    layerPerformanceEmpty.textContent = "Loading run snapshot...";
    try {
      const response = await fetch(
        `/api/layers/snapshot?path=${encodeURIComponent(entry.snapshot_path)}`,
      );
      const state = await response.json();
      if (!response.ok) throw new Error(state.error || "Could not load snapshot.");
      if (requestId === layerStatisticsRequest) renderLayerStatistics(state);
    } catch (error) {
      if (requestId === layerStatisticsRequest) {
        layerPerformanceEmpty.textContent = error.message || "Could not load snapshot.";
      }
    }
  } else {
    return loadLayerStatistics(entry?.repository || "", repositoryExists);
  }
}

async function loadLayerStatistics(root, repositoryExists = true) {
  const requestId = ++layerStatisticsRequest;
  const repository = typeof root === "string" ? root.trim() : "";
  layerPerformanceTbody.replaceChildren();
  layerPerformanceTableWrap.hidden = true;
  layerPerformanceEmpty.hidden = false;
  layerPerformanceSource.textContent = "";
  layerPerformanceTotal.textContent = "";
  layerPerformanceEmpty.textContent = repository
    ? "Loading layer statistics..."
    : "Select a repository from the analysis history to load its saved layer statistics.";
  if (!repository) return;

  const logEntry = allHistoryEntries.find((e) => e.repository === repository);

  if (!repositoryExists) {
    if (logEntry) {
      if (requestId === layerStatisticsRequest) renderLogEntryStatistics(logEntry);
    } else {
      layerPerformanceEmpty.textContent =
        "The repository folder no longer exists. The history record is preserved, but layer statistics are unavailable.";
    }
    return;
  }

  const query = new URLSearchParams({ root: repository });
  if (outputDirInput.value.trim()) query.set("output_dir", outputDirInput.value.trim());
  try {
    const response = await fetch(`/api/layers/status?${query.toString()}`);
    const state = await response.json();
    if (!response.ok) throw new Error(state.error || "Could not load layer statistics.");
    if (requestId !== layerStatisticsRequest) return;
    const hasLayerReports = Object.values(state.layers || {}).some(
      (l) => l.report && typeof l.report === "object" && Object.keys(l.report).length > 0,
    );
    if (hasLayerReports) {
      renderLayerStatistics(state);
    } else if (logEntry) {
      renderLogEntryStatistics(logEntry);
    } else {
      layerPerformanceEmpty.textContent = "No saved layer reports are available for this repository.";
    }
  } catch (error) {
    if (requestId !== layerStatisticsRequest) return;
    if (logEntry) {
      renderLogEntryStatistics(logEntry);
    } else {
      layerPerformanceEmpty.textContent = error.message || "Could not load layer statistics.";
    }
  }
}

function populateSettings(config) {
  const scan = config.scan;
  layerPromptDefaults = config.defaults?.layer_prompts || {};
  const storyLanguage = document.querySelector("#story-language");
  if (storyLanguage) storyLanguage.value = config.story_language || "en";
  ollamaBaseUrlInput.value = config.ollama.base_url;
  setModelPlaceholder(config.ollama.model, "Test the connection to load models.");
  settingsForm.elements.max_file_bytes.value = (scan.max_file_bytes / (1024 * 1024)).toFixed(3).replace(/\.?0+$/, "");
  settingsForm.elements.include_extensions.value = scan.include_extensions.join(", ");
  settingsForm.elements.ignore_dirs.value = scan.ignore_dirs.join(", ");
  settingsForm.elements.sensitive_patterns.value = scan.sensitive_patterns.join(", ");
  if (generationPromptTextarea) generationPromptTextarea.value = config.generation_prompt || "";
  Object.entries(layerSettingsModelSelects).forEach(([layer, select]) => {
    const layerConfig = config.layers?.[layer] || {};
    select.dataset.savedModel = layerConfig.model || "";
    layerPromptTextareas[layer].value = layerConfig.prompt || layerPromptDefaults[layer] || "";
  });
  populateLayerModelOptions(installedOllamaModels);
  applyTheme(config.ui?.theme || "system");
  updateLayerModelStatuses();
}

function setOllamaStatus(state, message) {
  ollamaStatus.dataset.state = state;
  ollamaStatusText.textContent = message;
}

function updateLayerModelStatuses() {
  [2, 3, 4].forEach((layer) => {
    const el = document.querySelector(`#layer-model-status-${layer}`);
    const textEl = document.querySelector(`#layer-model-status-text-${layer}`);
    const nameEl = document.querySelector(`#layer-model-name-${layer}`);
    if (!el || !textEl || !nameEl) return;
    const select = layerSettingsModelSelects[layer];
    const model = (select?.dataset.savedModel || select?.value || "").trim();
    nameEl.textContent = model;
    nameEl.title = model;
    if (!model) {
      el.dataset.state = "disconnected";
      textEl.textContent = "No model selected";
      return;
    }
    if (installedOllamaModels.length === 0) {
      el.dataset.state = "checking";
      textEl.textContent = "Ollama not connected";
      return;
    }
    if (installedOllamaModels.includes(model)) {
      el.dataset.state = "connected";
      textEl.textContent = "Available";
    } else {
      el.dataset.state = "disconnected";
      textEl.textContent = "Not installed";
    }
  });
}

function updateSidebarModel() {
  const model = ollamaModelSelect.value;
}

function setModelPlaceholder(model, emptyMessage) {
  const option = document.createElement("option");
  option.value = model;
  option.textContent = model || emptyMessage;
  ollamaModelSelect.replaceChildren(option);
  ollamaModelSelect.value = model;
  ollamaModelSelect.disabled = true;
  updateSidebarModel();
}

function setLayerModelPlaceholders(message) {
  Object.values(layerSettingsModelSelects).forEach((select) => {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = message;
    select.replaceChildren();
    select.append(option);
    select.disabled = true;
  });
}

function populateLayerModelOptions(models) {
  Object.entries(layerSettingsModelSelects).forEach(([layer, select]) => {
    const savedModel = select.dataset.savedModel || select.value;
    select.replaceChildren();
    if (savedModel && !models.includes(savedModel)) {
      const missing = document.createElement("option");
      missing.value = savedModel;
      missing.textContent = `${savedModel} (not installed; choose an available model)`;
      missing.disabled = true;
      select.append(missing);
    }
    models.forEach((model) => {
      const option = document.createElement("option");
      option.value = model;
      option.textContent = model;
      select.append(option);
    });
    if (models.length === 0 && !savedModel) {
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = "Test Ollama to load available models.";
      select.append(placeholder);
    }
    select.value = savedModel || models[0] || "";
    select.disabled = models.length === 0;
    select.dataset.savedModel = select.value;
  });
}

function populateOllamaModels(models, selectedModel) {
  if (!Array.isArray(models) || models.some((model) => typeof model !== "string")) {
    throw new Error("Ollama returned an invalid model list.");
  }
  installedOllamaModels = models;
  if (models.length === 0) {
    setModelPlaceholder(selectedModel, "No compatible model is installed.");
    populateLayerModelOptions(models);
    return false;
  }

  ollamaModelSelect.replaceChildren();
  models.forEach((model) => {
    const option = document.createElement("option");
    option.value = model;
    option.textContent = model;
    ollamaModelSelect.append(option);
  });
  ollamaModelSelect.value = models.includes(selectedModel) ? selectedModel : models[0];
  ollamaModelSelect.disabled = false;
  updateSidebarModel();
  populateLayerModelOptions(models);
  updateLayerModelStatuses();
  return true;
}

function splitList(value) {
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}

async function testOllamaConnection({ silent = false } = {}) {
  const selectedModel = ollamaModelSelect.value;
  installedOllamaModels = [];
  ollamaTestButton.disabled = true;
  setOllamaStatus("checking", "Checking connection...");
  setModelPlaceholder(selectedModel, "Checking models...");
  setLayerModelPlaceholders("Checking models...");
  ollamaFeedback.className = "settings-feedback";
  ollamaFeedback.textContent = silent
    ? "Checking the local Ollama connection..."
    : "Loading models available in local Ollama...";

  try {
    const response = await fetch("/api/ollama/models", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ base_url: ollamaBaseUrlInput.value.trim() }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not connect to Ollama.");
    if (!populateOllamaModels(result.models, selectedModel)) {
      setOllamaStatus("connected", "Conectado");
      ollamaFeedback.textContent = "Ollama is connected, but no generation-compatible model was found.";
      return;
    }

    setOllamaStatus("connected", "Conectado");
    ollamaFeedback.classList.add("is-success");
    ollamaFeedback.textContent = `${result.models.length} model(s) available.`;
  } catch (error) {
    setOllamaStatus("disconnected", "Not connected");
    setModelPlaceholder(selectedModel, "Test the connection to load models.");
    ollamaFeedback.classList.add("is-error");
    ollamaFeedback.textContent = error.message || "Could not connect to local Ollama.";
  } finally {
    ollamaTestButton.disabled = false;
  }
}

async function loadSettings() {
  try {
    const response = await fetch("/api/settings");
    const config = await response.json();
    if (!response.ok) throw new Error(config.error || "Could not load settings.");
    populateSettings(config);
    settingsFeedback.className = "settings-feedback";
    settingsFeedback.textContent = "Settings loaded from conf/settings.json.";
    await testOllamaConnection({ silent: true });
  } catch (error) {
    settingsFeedback.className = "settings-feedback is-error";
    settingsFeedback.textContent = error.message || "Could not load local settings.";
  }
}

navigationButtons.forEach((button) => {
  button.addEventListener("click", () => setPage(button.dataset.page));
});

function setSettingsTab(tabName) {
  settingsTabs.forEach((tab) => {
    const active = tab.dataset.settingsTab === tabName;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  settingsPanels.forEach((panel) => {
    panel.hidden = panel.dataset.settingsPanel !== tabName;
  });
}

settingsTabs.forEach((tab) => {
  tab.addEventListener("click", () => setSettingsTab(tab.dataset.settingsTab));
});

document.querySelector(".layer-settings-link [data-page='settings']")
  .addEventListener("click", () => setSettingsTab("ollama"));

document.querySelectorAll(".restore-layer-prompt").forEach((button) => {
  button.addEventListener("click", () => {
    const layer = button.dataset.restoreLayer;
    const defaultPrompt = layerPromptDefaults[layer];
    if (typeof defaultPrompt !== "string" || !defaultPrompt) {
      settingsFeedback.className = "settings-feedback is-error";
      settingsFeedback.textContent = `Original prompt for layer ${layer} is unavailable.`;
      return;
    }
    layerPromptTextareas[layer].value = defaultPrompt;
    settingsFeedback.className = "settings-feedback";
    settingsFeedback.textContent =
      `Original prompt for layer ${layer} restored in the editor. Save settings to apply it.`;
  });
});

Object.values(layerSettingsModelSelects).forEach((select) => {
  select.addEventListener("change", () => {
    select.dataset.savedModel = select.value;
  });
});

document.querySelectorAll("[data-go]").forEach((button) => {
  button.addEventListener("click", () => setPage(button.dataset.go));
});

historyRefresh.addEventListener("click", loadHistory);
if (historyStatusFilter) historyStatusFilter.addEventListener("change", loadHistory);
if (runSelector) {
  runSelector.addEventListener("change", () => {
    const snapshotPath = runSelector.value;
    const entry = allHistoryEntries.find((e) => e.snapshot_path === snapshotPath);
    if (entry) loadSnapshotOrStatistics(entry, entry.repository_exists);
  });
}
datasetCsvInput.addEventListener("change", (event) => {
  const file = event.target.files?.[0];
  if (file) loadDatasetFile(file);
});
datasetViewButtons.forEach((button) => {
  button.addEventListener("click", () => {
    activeDatasetView = button.dataset.datasetView;
    renderDatasetVisualization();
  });
});

ollamaModelSelect.addEventListener("change", updateSidebarModel);

const storyLanguageSelect = document.querySelector("#story-language");
if (storyLanguageSelect) {
  storyLanguageSelect.addEventListener("change", () => {
    if (settingsForm) settingsForm.requestSubmit();
  });
}

ollamaTestButton.addEventListener("click", () => testOllamaConnection());

ollamaBaseUrlInput.addEventListener("input", () => {
  const selectedModel = ollamaModelSelect.value;
  installedOllamaModels = [];
  setOllamaStatus("disconnected", "Connection not verified");
  setModelPlaceholder(selectedModel, "Test the connection to load models.");
  setLayerModelPlaceholders("Test the connection to load models.");
  ollamaFeedback.className = "settings-feedback";
  ollamaFeedback.textContent = "Test the connection to refresh the model list.";
});

settingsForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  settingsSaveButton.disabled = true;
  settingsFeedback.className = "settings-feedback";
  settingsFeedback.textContent = "Saving settings...";

  const payload = {
    scan: {
      max_file_bytes: Math.round(Number(settingsForm.elements.max_file_bytes.value) * 1024 * 1024),
      include_extensions: splitList(settingsForm.elements.include_extensions.value)
        .map((extension) => extension.toLowerCase()),
      ignore_dirs: splitList(settingsForm.elements.ignore_dirs.value),
      sensitive_patterns: splitList(settingsForm.elements.sensitive_patterns.value),
    },
    ollama: {
      base_url: settingsForm.elements.ollama_base_url.value.trim(),
      model: settingsForm.elements.ollama_model.value.trim(),
    },
    ui: {
      theme: settingsForm.elements.ui_theme.value,
    },
    story_language: document.querySelector("#story-language")?.value || "en",
    generation_prompt: generationPromptTextarea ? generationPromptTextarea.value : "",
    layers: Object.fromEntries(
      Object.entries(layerSettingsModelSelects).map(([layer, select]) => [
        layer,
        {
          model: select.value || select.dataset.savedModel || "",
          prompt: layerPromptTextareas[layer].value,
        },
      ]),
    ),
  };

  try {
    const response = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const config = await response.json();
    if (!response.ok) throw new Error(config.error || "Could not save settings.");
    populateSettings(config);
    settingsFeedback.classList.add("is-success");
    settingsFeedback.textContent = "Settings saved to conf/settings.json.";
    await testOllamaConnection({ silent: true });
  } catch (error) {
    settingsFeedback.classList.add("is-error");
    settingsFeedback.textContent = error.message || "Could not save settings.";
  } finally {
    settingsSaveButton.disabled = false;
  }
});

function setButtonState(button, loading, label) {
  button.disabled = loading;
  button.classList.toggle("is-loading", loading);
  button.querySelector(".button-label").textContent = label;
}

async function runScan(root) {
  setButtonState(inspectButton, true, "Inspecionando...");
  selectRepoButton.disabled = true;
  scanStats.hidden = true;
  fileTable.hidden = true;
  resultsNext.hidden = true;
  datasetPanel.hidden = true;
  layerWorkflow.hidden = true;
  fileList.replaceChildren();
  resultCount.textContent = "Analisando...";
  emptyState.hidden = false;
  setEmptyState("Inspection in progress", "Please wait while the scanner reads local files.");
  inspectFeedback.className = "form-feedback inspect-feedback";
  inspectFeedback.textContent = "Reading local files with the scanner filters...";

  try {
    const response = await fetch("/api/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ root }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not analyze the repository.");

    renderScan(result);
    window.localStorage.setItem(repositoryPathStorageKey, result.root || root);
    inspectFeedback.classList.add("is-success");
    inspectFeedback.textContent = "Inspection complete. The list includes only files compatible with the scanner.";
  } catch (error) {
    inspectFeedback.classList.add("is-error");
    inspectFeedback.textContent = error.message || "Could not connect to the local server.";
    resultCount.textContent = "Inspection failed";
    setEmptyState("Inspection not completed", "Correct the path and try again.");
  } finally {
    setButtonState(inspectButton, false, "Inspect Repository");
    selectRepoButton.disabled = false;
  }
}

async function selectDirectory() {
  setButtonState(selectRepoButton, true, "Selecting...");
  scanFeedback.className = "form-feedback";
  scanFeedback.textContent = "Waiting for repository folder selection...";

  try {
    const response = await fetch("/api/select-directory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ initial_dir: repositoryPathInput.value.trim() }),
    });
    const selection = await response.json();
    if (!response.ok) {
      throw new Error(selection.error || "Could not open the folder picker.");
    }
    if (selection.cancelled || !selection.path) {
      scanFeedback.className = "form-feedback";
      scanFeedback.textContent = "Folder selection cancelled.";
      return;
    }
    if (selection.exists === false) {
      throw new Error("The selected directory does not exist or is not accessible.");
    }

    repositoryPathInput.value = selection.path;
    window.localStorage.setItem(repositoryPathStorageKey, selection.path);
    scanFeedback.className = "form-feedback is-success";
    scanFeedback.textContent = "The repository exists and is ready for analysis.";
    inspectFeedback.className = "form-feedback inspect-feedback";
    inspectFeedback.textContent = "";
  } catch (error) {
    scanFeedback.className = "form-feedback is-error";
    scanFeedback.textContent = error.message || "Could not open the folder picker.";
    repositoryPathInput.focus();
  } finally {
    setButtonState(selectRepoButton, false, "Select Repository");
  }
}

selectRepoButton.addEventListener("click", async () => {
  await selectDirectory();
});

inspectButton.addEventListener("click", async () => {
  const root = repositoryPathInput.value.trim();
  if (!root) {
    inspectFeedback.className = "form-feedback inspect-feedback is-error";
    inspectFeedback.textContent = "Select a repository before inspection.";
    selectRepoButton.focus();
    return;
  }
  await runScan(root);
});

scanForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const root = repositoryPathInput.value.trim();
  if (!root) {
    await selectDirectory();
    return;
  }
  await runScan(root);
});

async function loadDefaultOutputDir() {
  try {
    const response = await fetch("/api/project-dir");
    const data = await response.json();
    if (response.ok && data.default_output_dir) {
      const savedOutputDirectory = window.localStorage.getItem(outputDirectoryStorageKey);
      outputDirInput.value = savedOutputDirectory || data.default_output_dir;
      outputDirFeedback.className = "form-feedback is-success";
      outputDirFeedback.textContent = savedOutputDirectory
        ? "Your saved output folder is restored."
        : "The application default folder is valid and ready.";
    }
  } catch {
    outputDirFeedback.className = "form-feedback is-error";
    outputDirFeedback.textContent = "Could not load the default path.";
  }
}

selectOutputDirButton.addEventListener("click", async () => {
  setButtonState(selectOutputDirButton, true, "Selecting...");
  outputDirFeedback.className = "form-feedback";
  outputDirFeedback.textContent = "Waiting for output folder selection...";
  try {
    const response = await fetch("/api/select-directory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ initial_dir: outputDirInput.value.trim() }),
    });
    const selection = await response.json();
    if (!response.ok) throw new Error(selection.error || "Could not open the folder picker.");
    if (selection.cancelled || !selection.path) {
      outputDirFeedback.className = "form-feedback";
      outputDirFeedback.textContent = "Selection cancelled.";
      return;
    }
    outputDirInput.value = selection.path;
    window.localStorage.setItem(outputDirectoryStorageKey, selection.path);
    outputDirFeedback.className = "form-feedback is-success";
    outputDirFeedback.textContent = "Output folder selected.";
  } catch (error) {
    outputDirFeedback.className = "form-feedback is-error";
    outputDirFeedback.textContent = error.message || "Could not select the folder.";
  } finally {
    setButtonState(selectOutputDirButton, false, "Change folder");
  }
});

outputDirInput.addEventListener("change", () => {
  const selectedDirectory = outputDirInput.value.trim();
  if (selectedDirectory) {
    window.localStorage.setItem(outputDirectoryStorageKey, selectedDirectory);
  }
  if (!datasetPanel.hidden) refreshLayerStatus(repositoryPathInput.value.trim());
});

function renderLayerReport(layer, report) {
  const container = document.querySelector(`#layer-report-${layer}`);
  const signature = report && typeof report === "object" ? JSON.stringify(report) : "";
  if (container.dataset.signature === signature) return;
  container.dataset.signature = signature;
  container.replaceChildren();
  if (!report || typeof report !== "object") {
    container.hidden = true;
    return;
  }
  const definitions = {
    1: [
      ["Source files scanned", "files_scanned"],
      ["Files processed", "files_processed"],
      ["Files with business logic", "files_with_business_logic"],
      ["Noise files removed", "noise_files_removed"],
      ["Unique files", "unique_files"],
      ["Duplicate files removed", "duplicate_files_removed"],
      ["Correlated modules", "modules_correlated"],
      ["Characters pruned", "chars_pruned"],
    ],
    2: [
      ["Modules processed", "modules_processed"],
      ["Modules total", "modules_total"],
      ["Code chunks processed", "chunks_processed"],
      ["Logical inventory items", "logical_inventory_items"],
      ["Rules extracted", "rules_extracted"],
      ["Verified rules", "rules_approved"],
      ["Unsupported evidence rejected", "hallucinations_rejected"],
      ["Duplicate rules removed", "duplicate_rules_removed"],
      ["Modules without rules", "modules_without_rules"],
      ["Models used", "models_used"],
      ["Model", "model"],
    ],
    3: [
      ["Base user stories", "base_stories"],
      ["Stories by language", "language_counts"],
      ["Rules processed", "rules_processed"],
      ["Rules completed", "rules_completed"],
      ["Micro-batch size", "batch_size"],
      ["Micro-batches completed", "micro_batches"],
      ["Single-item fallbacks", "fallback_calls"],
      ["Seconds per story", "seconds_per_story"],
      ["Models used", "models_used"],
      ["Model", "model"],
    ],
    4: [
      ["Base stories", "base_stories"],
      ["Stories expanded", "stories_processed"],
      ["Expansion factor", "expansion_factor"],
      ["Models used", "models_used"],
      ["Model", "model"],
      ["Final user stories", "final_stories"],
      ["Accepted variations", "variations_approved"],
      ["Rejected variations", "variations_rejected"],
      ["Near-duplicates removed", "near_duplicates_removed"],
      ["File size", "file_size_bytes"],
      ["Seconds per final story", "seconds_per_final_story"],
    ],
  };
  const list = document.createElement("dl");
  list.className = "layer-report-list";
  definitions[layer].forEach(([label, key]) => {
    if (report[key] === undefined || report[key] === null) return;
    const term = document.createElement("dt");
    const value = document.createElement("dd");
    term.textContent = label;
    if (key === "file_size_bytes") {
      value.textContent = formatBytes(Number(report[key]));
    } else if (key === "language_counts") {
      const counts = report.language_counts || {};
      value.textContent = `EN: ${Number(counts.en || 0).toLocaleString("en-US")} · `
        + `PT-BR: ${Number(counts["pt-BR"] || 0).toLocaleString("en-US")}`;
    } else if (key === "seconds_per_story" || key === "seconds_per_final_story") {
      value.textContent = `${Number(report[key]).toLocaleString("en-US")}s`;
    } else if (key === "expansion_factor") {
      value.textContent = `${Number(report[key]).toLocaleString("en-US")}x`;
    } else if (Array.isArray(report[key])) {
      value.textContent = report[key].join(", ");
    } else {
      value.textContent = typeof report[key] === "number"
        ? Number(report[key]).toLocaleString("en-US")
        : String(report[key]);
    }
    list.append(term, value);
  });
  if (typeof report.elapsed_seconds === "number") {
    const term = document.createElement("dt");
    const value = document.createElement("dd");
    term.textContent = "Elapsed time";
    value.textContent = formatElapsed(report.elapsed_seconds);
    list.append(term, value);
  }
  container.append(list);
  if (Array.isArray(report.model_runs) && report.model_runs.length > 0) {
    const heading = document.createElement("strong");
    heading.textContent = "Model and prompt history";
    const runs = document.createElement("ul");
    runs.className = "layer-report-model-runs";
    report.model_runs.forEach((run) => {
      const item = document.createElement("li");
      item.textContent =
        `${run.model} · ${Number(run.units_completed_at_start || 0)} units already checkpointed`
        + (run.prompt_revision ? ` · prompt ${run.prompt_revision}` : "");
      runs.append(item);
    });
    container.append(heading, runs);
  }
  if (report.persona_audit && typeof report.persona_audit === "object") {
    const heading = document.createElement("strong");
    heading.textContent = "Persona audit";
    const audit = document.createElement("dl");
    audit.className = "layer-report-list";
    Object.entries(report.persona_audit).forEach(([persona, counts]) => {
      const term = document.createElement("dt");
      const value = document.createElement("dd");
      term.textContent = persona.replace(/_/g, " ");
      value.textContent =
        `${Number(counts.accepted || 0)} accepted · ${Number(counts.rejected || 0)} rejected`;
      audit.append(term, value);
    });
    container.append(heading, audit);
  }
  if (Array.isArray(report.inventory_samples) && report.inventory_samples.length > 0) {
    const heading = document.createElement("strong");
    heading.textContent = "Logical inventory samples";
    const samples = document.createElement("ul");
    report.inventory_samples.forEach((sample) => {
      const item = document.createElement("li");
      item.textContent = `${sample.module}: ${sample.item}`;
      samples.append(item);
    });
    container.append(heading, samples);
  }
  if (Array.isArray(report.samples) && report.samples.length > 0) {
    const heading = document.createElement("strong");
    heading.textContent = layer === 2 ? "Verified rule samples"
      : layer === 4 ? "Base and persona samples"
        : "Sample stories";
    const samples = document.createElement("ul");
    report.samples.forEach((sample) => {
      const item = document.createElement("li");
      if (sample.rule) {
        item.textContent = `${sample.feature}: ${sample.rule} Evidence: ${sample.evidence}`;
      } else if (sample.base_story) {
        const variations = [
          ["Agile PO", sample.po_agil],
          ["Technical QA", sample.qa_tecnico],
          ["Subjective PO", sample.po_subjetivo],
        ].filter(([, text]) => text);
        item.textContent = `${sample.feature}: ${sample.base_story}`
          + variations.map(([persona, text]) => ` | ${persona}: ${text}`).join("");
      } else {
        item.textContent = `${sample.feature}: ${sample.story}`
          + (sample.module ? ` (${sample.module} · ${sample.source_file})` : "");
      }
      samples.append(item);
    });
    container.append(heading, samples);
  }
  if (report.pipeline_performance && Array.isArray(report.pipeline_performance.layers)) {
    const heading = document.createElement("strong");
    heading.textContent = "Four-layer performance summary";
    const summary = document.createElement("ul");
    report.pipeline_performance.layers.forEach((item) => {
      const row = document.createElement("li");
      const models = Array.isArray(item.models) ? item.models.join(", ") : String(item.models || "");
      row.textContent =
        `Layer ${item.layer}: ${Number(item.volume || 0).toLocaleString("en-US")} units`
        + (models ? ` · ${models}` : "")
        + ` · ${formatElapsed(Math.round(Number(item.elapsed_seconds || 0)))}`;
      summary.append(row);
    });
    const total = document.createElement("p");
    total.textContent =
      `Total ${formatElapsed(Math.round(Number(report.pipeline_performance.total_elapsed_seconds || 0)))}`
      + ` · ${Number(report.pipeline_performance.seconds_per_final_story || 0).toLocaleString("en-US")}s per final story`
      + ` · ${Number(report.pipeline_performance.expansion_factor || 0).toLocaleString("en-US")}x expansion`;
    container.append(heading, summary, total);
  }
  if (Array.isArray(report.outputs) && report.outputs.length > 0) {
    report.outputs.forEach((output) => {
      const path = document.createElement("p");
      path.className = "layer-output-path";
      path.textContent =
        `CSV (${output.language}, ${Number(output.final_stories || 0).toLocaleString("en-US")} records): `
        + output.output_path;
      container.append(path);
    });
  } else if (report.output_path) {
    const path = document.createElement("p");
    path.className = "layer-output-path";
    path.textContent = `CSV saved to: ${report.output_path}`;
    container.append(path);
  }
  if (report.portal_path) {
    const portal = document.createElement("p");
    portal.className = "layer-output-path";
    portal.textContent = `Artifact portal: ${report.portal_path}`;
    container.append(portal);
  }
  container.hidden = false;
}

function renderLayerProgress(layer, layerState, active) {
  const container = document.querySelector(`#layer-progress-${layer}`);
  container.hidden = !active;
  if (!active) return;

  const total = Math.max(Number(layerState.total) || 0, 0);
  const progress = Math.max(Number(layerState.progress) || 0, 0);
  const progressAtStart = Math.max(Number(layerState.progress_at_start) || 0, 0);
  const percent = total > 0 ? Math.min(100, Math.round(progress * 100 / total)) : 0;
  const startedAt = Date.parse(layerState.started_at || "");
  const elapsed = Number.isFinite(startedAt)
    ? Math.max(0, Math.floor((Date.now() - startedAt) / 1000))
    : 0;
  const processedThisRun = Math.max(progress - progressAtStart, 0);
  const remainingUnits = Math.max(total - progress, 0);
  const isFinalizing = /^Finalizing/i.test(String(layerState.detail || ""));
  const remainingSeconds = processedThisRun > 0 && elapsed > 0
    ? Math.ceil(elapsed * remainingUnits / processedThisRun)
    : null;

  container.querySelector(".layer-progress-label").textContent =
    `Layer ${layer}: ${LAYER_TITLES[layer]}`;
  container.querySelector(".layer-progress-elapsed").textContent =
    `Elapsed: ${formatElapsed(elapsed)}`;
  container.querySelector(".layer-progress-remaining").textContent =
    isFinalizing
      ? "Remaining: finalizing…"
      : remainingSeconds === null
        ? "Remaining: estimating…"
        : `Remaining: ${formatElapsed(remainingSeconds)}`;
  container.querySelector(".layer-progress-percent").textContent = `${percent}%`;
  container.querySelector(".progress-fill").style.width = `${percent}%`;
  container.querySelector(".progress-track").setAttribute("aria-valuenow", percent);
  container.querySelector(".progress-detail").textContent =
    layerState.detail || `${progress}/${total} units processed`;
}

function renderLayerSummary(layer, layerState) {
  const container = document.querySelector(`#layer-summary-${layer}`);
  const report = layerState.report;
  if (layerState.status !== "completed" || !report || typeof report !== "object") {
    container.hidden = true;
    container.replaceChildren();
    return;
  }

  const count = (key) => Number(report[key] || 0).toLocaleString("en-US");
  let summary;
  if (layer === 1) {
    summary = `${count("files_scanned")} files → ${count("unique_files")} unique → `
      + `${count("modules_correlated")} modules`;
  } else if (layer === 2) {
    summary = `${count("rules_approved")} verified rules · `
      + `${count("hallucinations_rejected")} unsupported claims rejected`;
  } else if (layer === 3) {
    summary = `${count("base_stories")} base User Stories · `
      + `${count("micro_batches")} micro-batches · ${count("fallback_calls")} fallbacks`;
  } else {
    const languageCounts = report.language_counts || {};
    const perLanguageCounts = Object.keys(languageCounts).length > 0
      ? `EN: ${Number(languageCounts.en || 0).toLocaleString("en-US")} · `
        + `PT-BR: ${Number(languageCounts["pt-BR"] || 0).toLocaleString("en-US")} · `
      : "";
    summary = `${count("final_stories")} final records · ${perLanguageCounts}`
      + `${count("variations_approved")} approved variations · `
      + `${count("near_duplicates_removed")} near-duplicates removed · `
      + `${formatBytes(Number(report.file_size_bytes || 0))}`;
  }

  const artifactPath = layer === 4
    ? report.file_name
    : String(layerState.checkpoint || "").split(/[\\/]/).slice(-2).join("/");
  const lead = document.createElement("strong");
  lead.textContent =
    `✓ Layer ${layer} completed in ${formatElapsed(Number(report.elapsed_seconds || 0))}`;
  const details = document.createElement("span");
  details.textContent = `: ${summary}${artifactPath ? ` · ${artifactPath}` : ""}`;
  container.replaceChildren(lead, details);
  container.dataset.layer = String(layer);
  container.hidden = false;
}

function renderLayerState(state) {
  const layers = state.layers || {};
  const activeLayer = state.running_layer;
  const active = Number.isInteger(activeLayer);
  const activeJob = state.active_job;
  const activeElsewhere = !active
    && Number.isInteger(activeJob?.layer);
  inspectButton.disabled = active;
  selectRepoButton.disabled = active;
  repositoryPathInput.disabled = active;
  outputDirInput.disabled = active;
  selectOutputDirButton.disabled = active;
  const layerOutputs = {
    1: "modules_correlated",
    2: "rules_approved",
    3: "base_stories",
  };
  const previousComplete = (layer) => Array.from({ length: layer - 1 }, (_, index) => {
    const previousLayer = index + 1;
    const previous = layers[String(previousLayer)];
    return previous?.status === "completed"
      && Number(previous.report?.[layerOutputs[previousLayer]] || 0) > 0;
  }).every(Boolean);

  layerRunButtons.forEach((button) => {
    const layer = Number(button.dataset.layer);
    const layerState = layers[String(layer)] || { status: "pending" };
    const status = layerState.status || "pending";
    const statusElement = document.querySelector(`#layer-status-${layer}`);
    const labels = {
      pending: "Pending",
      running: "Processing",
      completed: "Completed",
      paused: "Paused · checkpoint saved",
      error: "Error · checkpoint retained",
    };
    statusElement.textContent = labels[status] || status;
    statusElement.dataset.status = status;
    const errorElement = document.querySelector(`#layer-error-${layer}`);
    const layerError = status === "error" ? layerState.error : "";
    errorElement.textContent = layerError || "";
    errorElement.hidden = !layerError;
    renderLayerReport(layer, status === "running" ? null : layerState.report);
    renderLayerSummary(layer, layerState);
    renderLayerProgress(layer, layerState, activeLayer === layer);
    const canRun = !active && previousComplete(layer)
      && !activeElsewhere
      && ["pending", "paused", "error", "completed"].includes(status);
    button.disabled = !canRun;
    button.title = activeElsewhere
      ? `Layer ${activeJob.layer} is processing for ${activeJob.root || "another repository"}.`
      : layer > 1 && !previousComplete(layer)
        ? "Complete the previous layer with a non-empty result before continuing."
        : "";
    button.textContent = status === "completed"
      ? "Run again"
      : status === "paused" || status === "error"
        ? "Resume layer"
        : `Run layer ${layer}`;
  });

  if (!active) cancelRequested = false;
  cancelLayerButtons.forEach((button) => {
    const buttonLayer = Number(button.closest("[data-layer-progress]")?.dataset.layerProgress);
    const activeLayerButton = active && activeLayer === buttonLayer;
    button.hidden = !activeLayerButton;
    button.disabled = !activeLayerButton || cancelRequested;
    button.querySelector(".button-label").textContent =
      cancelRequested ? "Stopping..." : "Stop layer";
  });
  if (!active) {
    const failedLayer = [1, 2, 3, 4].find((layer) =>
      layers[String(layer)]?.status === "error");
    const pausedLayer = [1, 2, 3, 4].find((layer) =>
      layers[String(layer)]?.status === "paused");
    if (activeElsewhere) {
      datasetFeedback.className = "is-error";
      datasetFeedback.textContent =
        `Layer ${activeJob.layer} is processing for ${activeJob.root || "another repository"}. ` +
        "Wait for it to finish before starting a layer here.";
    } else if (failedLayer) {
      datasetFeedback.className = "is-error";
      datasetFeedback.textContent =
        `Layer ${failedLayer} failed: ${layers[String(failedLayer)].error || "unknown error"}`;
    } else if (pausedLayer) {
      datasetFeedback.className = "";
      datasetFeedback.textContent =
        `Layer ${pausedLayer} stopped at a safe checkpoint. Resume it or review an earlier report.`;
    } else {
      const completedLayer = [4, 3, 2, 1].find(
        (layer) => layers[String(layer)]?.status === "completed",
      );
      if (completedLayer && completedLayer < 4) {
        datasetFeedback.className = "";
        datasetFeedback.textContent =
          `Layer ${completedLayer} is complete. Review its report, then run layer ${completedLayer + 1}.`;
      }
    }
  }

  const finalReport = layers["4"]?.status === "completed" ? layers["4"].report : null;
  if (finalReport) {
    const totalElapsed = [1, 2, 3, 4].reduce(
      (total, layer) => total + Number(layers[String(layer)]?.report?.elapsed_seconds || 0),
      0,
    );
    dsElapsed.textContent = formatElapsed(Math.round(totalElapsed));
    const languageCounts = finalReport.language_counts || {};
    dsStories.textContent = Array.isArray(finalReport.outputs)
      && finalReport.outputs.length > 1
      ? `EN: ${Number(languageCounts.en || 0).toLocaleString("en-US")} · `
        + `PT-BR: ${Number(languageCounts["pt-BR"] || 0).toLocaleString("en-US")}`
      : Number(finalReport.final_stories || 0).toLocaleString("en-US");
    dsSize.textContent = formatBytes(Number(finalReport.file_size_bytes || 0));
    dsColumns.textContent = "7";
    dsPath.textContent = Array.isArray(finalReport.file_names)
      ? finalReport.file_names.join("; ")
      : finalReport.file_name || "—";
    dsPath.title = Array.isArray(finalReport.output_paths)
      ? finalReport.output_paths.join("\n")
      : finalReport.output_path || "";
    datasetStats.hidden = false;
    if (activeElsewhere) {
      datasetFeedback.className = "is-error";
      datasetFeedback.textContent =
        `Layer ${activeJob.layer} is processing for ${activeJob.root || "another repository"}. ` +
        "Wait for it to finish before starting a layer here.";
    } else {
      datasetFeedback.className = state.history_warning ? "is-error" : "is-success";
      datasetFeedback.textContent = state.history_warning
        || "Four-layer pipeline completed and the final CSV was exported.";
    }
  } else {
    datasetStats.hidden = true;
  }
}

const LAYER_TITLES = {
  1: "Structural analysis",
  2: "Technical reverse engineering",
  3: "User Story generation",
  4: "Persona expansion and export",
};

async function refreshLayerStatus(root) {
  if (!root) return;
  const outputDirectory = outputDirInput.value.trim();
  const scope = `${root}\n${outputDirectory}`;
  if (layerStatusRequestPending) {
    if (scope !== layerStatusScope) {
      if (layerStatusPoller) {
        clearInterval(layerStatusPoller);
        layerStatusPoller = null;
      }
      layerStatusScope = scope;
      queuedLayerStatusRoot = root;
    }
    return;
  }
  if (scope !== layerStatusScope && layerStatusPoller) {
    clearInterval(layerStatusPoller);
    layerStatusPoller = null;
  }
  layerStatusScope = scope;
  layerStatusRequestPending = true;
  const query = new URLSearchParams({ root });
  if (outputDirectory) query.set("output_dir", outputDirectory);
  try {
    const response = await fetch(`/api/layers/status?${query.toString()}`);
    const state = await response.json();
    if (!response.ok) throw new Error(state.error || "Could not load layer status.");
    if (scope !== layerStatusScope) return;
    renderLayerState(state);
    if (state.running_layer || state.active_job) {
      if (!layerStatusPoller) {
        layerStatusPoller = setInterval(() => refreshLayerStatus(root), 1000);
      }
    } else if (layerStatusPoller) {
      clearInterval(layerStatusPoller);
      layerStatusPoller = null;
    }
  } catch (error) {
    if (scope === layerStatusScope) {
      datasetFeedback.className = "is-error";
      datasetFeedback.textContent = error.message || "Could not load layer status.";
    }
  } finally {
    layerStatusRequestPending = false;
    if (queuedLayerStatusRoot) {
      const nextRoot = queuedLayerStatusRoot;
      queuedLayerStatusRoot = "";
      refreshLayerStatus(nextRoot);
    }
  }
}

async function runLayer(layer) {
  if (layerStartPending) return;
  if (layer > 1 && ollamaStatus.dataset.state !== "connected") {
    datasetFeedback.className = "is-error";
    datasetFeedback.textContent = "Ollama server is not available. Check the connection in Settings before running this layer.";
    window.alert("Ollama server is not available.\nCheck the connection in Settings before running this layer.");
    return;
  }
  const root = repositoryPathInput.value.trim();
  if (!root) {
    datasetFeedback.className = "is-error";
    datasetFeedback.textContent = "Select and inspect a repository before running a layer.";
    return;
  }
  const statusElement = document.querySelector(`#layer-status-${layer}`);
  const restart = statusElement.dataset.status === "completed";
  if (restart && !window.confirm(
    `Re-running layer ${layer} will invalidate checkpoints and reports for all later layers. Continue?`,
  )) return;

  layerStartPending = true;
  datasetFeedback.className = "";
  datasetFeedback.textContent = `Starting layer ${layer}...`;
  datasetStats.hidden = true;
  cancelRequested = false;
  layerRunButtons.forEach((button) => {
    button.disabled = true;
  });
  renderLayerProgress(layer, {
    progress: 0,
    total: 0,
    progress_at_start: 0,
    started_at: new Date().toISOString(),
    detail: "Preparing checkpoint and validating the previous layer.",
  }, true);
  cancelLayerButtons.forEach((button) => {
    button.hidden = true;
  });
  try {
    const response = await fetch("/api/layers/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        root,
        output_dir: outputDirInput.value.trim(),
        layer,
        restart,
      }),
    });
    const result = await response.json();
    if (!response.ok) {
      const errorMessage = result.error || "Could not start this layer.";
      const conflictCode = response.status === 409 && typeof result.code === "string"
        ? ` (${result.code})`
        : "";
      throw new Error(`HTTP ${response.status}${conflictCode}: ${errorMessage}`);
    }
    renderLayerState(result.state);
    datasetFeedback.textContent = `Layer ${layer} is processing. You can stop it at the next safe checkpoint.`;
    if (layerStatusPoller) clearInterval(layerStatusPoller);
    layerStatusPoller = setInterval(() => refreshLayerStatus(root), 1000);
  } catch (error) {
    const errorMessage = error.message || "Could not start this layer.";
    await refreshLayerStatus(root);
    datasetFeedback.className = "is-error";
    datasetFeedback.textContent = `Could not start layer ${layer}: ${errorMessage}`;
  } finally {
    layerStartPending = false;
  }
}

layerRunButtons.forEach((button) => {
  button.addEventListener("click", () => runLayer(Number(button.dataset.layer)));
});

async function requestLayerCancellation() {
  cancelLayerButtons.forEach((button) => {
    button.disabled = true;
    button.querySelector(".button-label").textContent = "Stopping...";
  });
  try {
    const response = await fetch("/api/layers/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not stop the layer.");
    cancelRequested = true;
    document.querySelectorAll(".layer-progress:not([hidden]) .progress-detail")
      .forEach((detail) => {
        detail.textContent = "Stop requested; saving progress at the next safe checkpoint...";
      });
  } catch (error) {
    cancelRequested = false;
    cancelLayerButtons.forEach((button) => {
      button.disabled = button.hidden;
      button.querySelector(".button-label").textContent = "Stop layer";
    });
    datasetFeedback.className = "is-error";
    datasetFeedback.textContent = error.message || "Could not stop the layer.";
  }
}

cancelLayerButtons.forEach((button) => {
  button.addEventListener("click", requestLayerCancellation);
});

setPage("overview");
loadSettings();
loadDefaultOutputDir();
