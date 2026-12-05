const passportForm = document.querySelector("#passport-form");
const fileInput = document.querySelector("#file-input");
const dropZone = document.querySelector("#drop-zone");
const fileName = document.querySelector("#file-name");
const demoButton = document.querySelector("#demo-button");
const fileStatus = document.querySelector("#file-status");
const headerRowInput = document.querySelector("#header-row");
const regionSelect = document.querySelector("#region-select");
const submitButton = document.querySelector("#submit-button");
const appMessage = document.querySelector("#app-message");
const emptyState = document.querySelector("#empty-state");
const passportResult = document.querySelector("#passport-result");
const resultTitle = document.querySelector("#result-title");
const resultSummary = document.querySelector("#result-summary");
const resultBody = document.querySelector("#result-body");
const downloadPassport = document.querySelector("#download-passport");
const downloadErrors = document.querySelector("#download-errors");

const numberFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const smallNumberFormat = new Intl.NumberFormat("ru-RU", { notation: "scientific", maximumFractionDigits: 2 });
const changeFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2, signDisplay: "exceptZero" });
const indicators = new Map([
    ["population", { name: "Численность населения", unit: "чел." }],
    ["retail_turnover_rub", { name: "Оборот розничной торговли", unit: "руб." }],
]);

let selectedFile = null;
let datasetHeaderRow = 1;
let rowErrors = [];
let currentPassport = null;
let activeRequest = null;

function showStatus(element, message = "", tone = "") {
    element.textContent = message;
    if (tone) {
        element.dataset.tone = tone;
    } else {
        delete element.dataset.tone;
    }
}

function startRequest() {
    cancelRequest();
    activeRequest = new AbortController();
    return activeRequest;
}

function cancelRequest() {
    // Новый файл или регион отменяет запрос, который относится к прошлому выбору.
    activeRequest?.abort();
    activeRequest = null;
}

function finishRequest(request) {
    if (activeRequest === request) {
        activeRequest = null;
        submitButton.disabled = !regionSelect.value;
    }
}

function setRegions(regions = [], placeholder = "Сначала загрузите таблицу") {
    const emptyOption = new Option(placeholder, "");
    regionSelect.replaceChildren(emptyOption);
    for (const region of regions) {
        regionSelect.add(new Option(region, region));
    }
    regionSelect.disabled = regions.length === 0;
    submitButton.disabled = true;
}

function setRowErrors(errors) {
    rowErrors = Array.isArray(errors) ? errors : [];
    downloadErrors.hidden = rowErrors.length === 0;
}

function clearPassport() {
    currentPassport = null;
    emptyState.hidden = false;
    passportResult.hidden = true;
    resultBody.replaceChildren();
    showStatus(appMessage);
}

function errorMessage(detail) {
    if (typeof detail === "string") {
        return detail;
    }
    if (Array.isArray(detail)) {
        return detail.map(errorMessage).filter(Boolean).join(" · ");
    }
    if (detail && typeof detail === "object") {
        return errorMessage(detail.message ?? detail.msg);
    }
    return "";
}

async function postTable(path, file, signal, { headerRow = 1, region = "" } = {}) {
    const formData = new FormData();
    formData.append("file", file);
    if (region) {
        formData.append("region", region);
    }

    const url = headerRow === 1 ? path : `${path}?header_row=${headerRow}`;
    const response = await fetch(url, { method: "POST", body: formData, signal });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
        const error = new Error(errorMessage(data?.detail) || `Ошибка сервиса (${response.status}).`);
        error.rowErrors = data?.detail?.errors;
        throw error;
    }
    return data;
}

async function loadDataset(file) {
    const request = startRequest();
    const { signal } = request;
    selectedFile = file;
    setRegions();
    setRowErrors([]);
    clearPassport();

    try {
        if (file === null) {
            fileName.textContent = "Пример Росстата";
            showStatus(fileStatus, "Загружаем пример…");
            const response = await fetch("/example-wide.csv", { signal });
            if (!response.ok) {
                throw new Error("Не удалось загрузить пример Росстата.");
            }
            const content = await response.blob();
            file = new File([content], "example_rosstat_wide.csv", { type: "text/csv" });
        }

        if (signal.aborted) {
            return;
        }
        selectedFile = file;
        fileName.textContent = file.name;
        if (!/\.(csv|xlsx)$/i.test(file.name)) {
            throw new Error("Выберите файл с расширением .csv или .xlsx.");
        }

        const headerRow = headerRowInput.valueAsNumber;
        if (!Number.isSafeInteger(headerRow) || headerRow < 1) {
            throw new Error("Укажите положительный целый номер строки заголовка.");
        }

        showStatus(fileStatus, "Читаем таблицу…");
        const data = await postTable("/clean", file, signal, { headerRow });
        if (signal.aborted) {
            return;
        }
        if (!Array.isArray(data?.records) || !Array.isArray(data?.errors)) {
            throw new Error("Сервис вернул ответ в неожиданном формате.");
        }

        datasetHeaderRow = headerRow;
        setRowErrors(data.errors);
        const regions = [...new Set(data.records.map((record) => record.region))];
        regions.sort((first, second) => first.localeCompare(second, "ru-RU"));
        const errorCount = numberFormat.format(rowErrors.length);
        if (regions.length === 0) {
            setRegions([], "В таблице нет доступных регионов");
            showStatus(fileStatus, `Нет записей для расчёта. Строк с ошибками — ${errorCount}.`, "error");
            return;
        }

        setRegions(regions, "Выберите регион");
        const validCount = numberFormat.format(data.records.length);
        showStatus(fileStatus, `Записей для расчёта — ${validCount}, строк с ошибками — ${errorCount}.`, "success");
    } catch (error) {
        if (!signal.aborted) {
            showStatus(fileStatus, requestError(error, "Не удалось прочитать таблицу. Попробуйте ещё раз."), "error");
        }
    } finally {
        finishRequest(request);
    }
}

function requestError(error, fallback) {
    return error instanceof TypeError ? fallback : error.message;
}

function formatValue(value, unit = "") {
    if (!Number.isFinite(value)) {
        return "—";
    }
    const format = value !== 0 && Math.abs(value) < 0.01 ? smallNumberFormat : numberFormat;
    return unit ? `${format.format(value)} ${unit}` : format.format(value);
}

function renderPassport(data) {
    const rows = document.createDocumentFragment();
    const names = new Set();
    let firstYear = Infinity;
    let lastYear = -Infinity;

    for (const item of data.indicators) {
        const definition = indicators.get(item.indicator);
        const unit = definition?.unit;
        const change = item.change_percent;
        const cells = [
            definition?.name ?? item.indicator,
            String(item.year),
            formatValue(item.value, unit),
            Number.isFinite(change) ? `${changeFormat.format(change)} %` : "—",
            Number.isInteger(item.rank) ? `${numberFormat.format(item.rank)} из ${numberFormat.format(item.compared_regions)}` : "—",
            formatValue(item.per_capita, unit),
        ];
        const row = document.createElement("tr");
        for (const value of cells) {
            const cell = document.createElement("td");
            cell.textContent = value;
            row.append(cell);
        }
        const changeCell = row.children[3];
        changeCell.classList.add("metric-change");
        if (change) {
            changeCell.dataset.direction = change > 0 ? "up" : "down";
        }
        rows.append(row);
        names.add(item.indicator);
        firstYear = Math.min(firstYear, item.year);
        lastYear = Math.max(lastYear, item.year);
    }

    const years = firstYear === lastYear ? String(firstYear) : `${firstYear}–${lastYear}`;
    resultTitle.textContent = data.region;
    resultSummary.textContent = `${years} · Показателей — ${numberFormat.format(names.size)}`;
    resultBody.replaceChildren(rows);
    emptyState.hidden = true;
    passportResult.hidden = false;
}

fileInput.addEventListener("change", () => {
    const file = fileInput.files[0];
    // Сброс позволяет повторно загрузить тот же файл, если его исправили.
    fileInput.value = "";
    if (file) {
        loadDataset(file);
    }
});

dropZone.addEventListener("dragover", (event) => {
    if (event.dataTransfer.types.includes("Files")) {
        event.preventDefault();
        dropZone.classList.add("is-drag-over");
    }
});

dropZone.addEventListener("dragleave", (event) => {
    if (!event.relatedTarget || !dropZone.contains(event.relatedTarget)) {
        dropZone.classList.remove("is-drag-over");
    }
});

dropZone.addEventListener("drop", (event) => {
    event.preventDefault();
    dropZone.classList.remove("is-drag-over");
    const file = event.dataTransfer.files[0];
    if (file) {
        loadDataset(file);
    }
});

demoButton.addEventListener("click", () => {
    headerRowInput.value = "1";
    loadDataset(null);
});

headerRowInput.addEventListener("change", () => {
    if (selectedFile) {
        loadDataset(selectedFile);
    }
});

regionSelect.addEventListener("change", () => {
    cancelRequest();
    clearPassport();
    submitButton.disabled = !regionSelect.value;
});

passportForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const region = regionSelect.value;
    if (!selectedFile || !region) {
        return;
    }

    const request = startRequest();
    const { signal } = request;
    clearPassport();
    submitButton.disabled = true;
    showStatus(appMessage, "Считаем показатели…");

    try {
        const data = await postTable("/passport", selectedFile, signal, { headerRow: datasetHeaderRow, region });
        if (signal.aborted) {
            return;
        }
        if (!Array.isArray(data?.indicators)) {
            throw new Error("Сервис вернул ответ в неожиданном формате.");
        }
        setRowErrors(data.errors);
        if (data.indicators.length === 0) {
            showStatus(appMessage, "По выбранному региону нет корректных данных.", "error");
            return;
        }
        renderPassport(data);
        currentPassport = data;
        showStatus(appMessage, `Паспорт региона «${data.region}» готов.`, "success");
    } catch (error) {
        if (!signal.aborted) {
            if (Array.isArray(error.rowErrors)) {
                setRowErrors(error.rowErrors);
            }
            showStatus(appMessage, requestError(error, "Не удалось рассчитать паспорт. Попробуйте ещё раз."), "error");
        }
    } finally {
        finishRequest(request);
    }
});

function saveDownload(content, filename, contentType) {
    const blob = new Blob([content], { type: contentType });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function csvCell(value) {
    if (typeof value === "number") {
        return Number.isFinite(value) ? String(value).replace(".", ",") : "";
    }

    let text = value ?? "";
    // Апостроф заставляет табличный редактор читать такое название как текст.
    if (/^[\t\r\n]|^[\s\p{Cf}]*[=+\-@＝＋－＠]/u.test(text)) {
        text = `'${text}`;
    }
    return /[;"\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function passportCsv({ region, indicators: rows }) {
    const columns = [
        "Регион", "Показатель", "Единица измерения", "Год", "Значение", "Изменение к прошлому году, %",
        "Место", "Регионов в сравнении", "На душу населения",
    ];
    const lines = [columns.join(";")];
    for (const row of rows) {
        const definition = indicators.get(row.indicator);
        const values = [
            region, definition?.name ?? row.indicator, definition?.unit, row.year, row.value,
            row.change_percent, row.rank, row.compared_regions, row.per_capita,
        ];
        lines.push(values.map(csvCell).join(";"));
    }
    // BOM помогает Excel распознать кодировку с кириллицей.
    return `\uFEFF${lines.join("\r\n")}\r\n`;
}

downloadPassport.addEventListener("click", () => {
    if (currentPassport) {
        saveDownload(passportCsv(currentPassport), "passport.csv", "text/csv;charset=utf-8");
    }
});

downloadErrors.addEventListener("click", () => {
    if (rowErrors.length > 0) {
        saveDownload(JSON.stringify(rowErrors, null, 2), "row-errors.json", "application/json;charset=utf-8");
    }
});
