const passportForm = document.querySelector("#passport-form");
const fileInput = document.querySelector("#file-input");
const dropZone = document.querySelector("#drop-zone");
const fileName = document.querySelector("#file-name");
const demoButton = document.querySelector("#demo-button");
const githubButton = document.querySelector("#github-button");
const fileStatus = document.querySelector("#file-status");
const headerRowInput = document.querySelector("#header-row");
const regionSelect = document.querySelector("#region-select");
const yearField = document.querySelector("#year-field");
const yearSelect = document.querySelector("#year-select");
const submitButton = document.querySelector("#submit-button");
const appMessage = document.querySelector("#app-message");
const emptyState = document.querySelector("#empty-state");
const passportResult = document.querySelector("#passport-result");
const downloadErrors = document.querySelector("#download-errors");
const regionalOrigins = new WeakMap();
const supplementOrigins = new WeakMap();
const numberFormat = new Intl.NumberFormat("ru-RU");
const githubSource = {
    path: "/github-rosstat.csv",
    filename: "github_rosstat_2019_2023.csv",
    label: "Таблицы Росстата с GitHub",
    failure: "Не удалось загрузить таблицы Росстата с GitHub.",
};

let selectedFile = null;
let datasetHeaderRow = 1;
let datasetYears = {};
let activeRequest = null;
let activeDownload = null;

function showStatus(element, message = "", tone = "") {
    element.textContent = message;
    if (tone) {
        element.dataset.tone = tone;
    } else {
        delete element.dataset.tone;
    }
}

function cancelRequests() {
    // При смене исходных данных старый ответ больше не нужен.
    activeRequest?.abort();
    activeDownload?.abort();
    activeRequest = null;
    activeDownload = null;
}

function startRequest() {
    cancelRequests();
    activeRequest = new AbortController();
    return activeRequest;
}

function finishRequest(request) {
    if (activeRequest === request) {
        activeRequest = null;
        submitButton.disabled = !regionSelect.value;
    }
}

function setRegions(regions = [], placeholder = "Сначала загрузите таблицу") {
    regionSelect.replaceChildren(new Option(placeholder, ""));
    for (const region of regions) {
        regionSelect.add(new Option(region, region));
    }
    regionSelect.disabled = regions.length === 0;
    submitButton.disabled = true;
}

function setYears() {
    const years = datasetYears[regionSelect.value] ?? [];
    const previous = yearSelect.value;
    yearSelect.replaceChildren(...years.map(year => new Option(year, year)));
    yearField.hidden = years.length === 0;
    yearField.parentElement.classList.toggle("with-year", years.length > 0);
    yearSelect.disabled = yearField.hidden;
    if (years.length) {
        yearSelect.add(new Option("Все годы", ""));
        if (years.includes(Number(previous))) yearSelect.value = previous;
    }
}

function clearPassport() {
    emptyState.hidden = false;
    passportResult.hidden = true;
    passportResult.replaceChildren();
    showStatus(appMessage);
}

function errorMessage(detail) {
    if (typeof detail === "string") {
        return detail;
    }
    if (Array.isArray(detail)) {
        return detail.map(errorMessage).filter(Boolean).join(" · ");
    }
    return detail ? errorMessage(detail.message ?? detail.msg) : "";
}

async function checked(response, fallback = `Ошибка сервиса (${response.status}).`) {
    if (!response.ok) {
        const data = await response.json().catch(() => null);
        throw new Error(errorMessage(data?.detail) || fallback);
    }
    return response;
}

async function postTable(path, signal, {
    file = selectedFile, headerRow = datasetHeaderRow, region = "", year = "", report = false, includeYears = false,
} = {}) {
    const formData = new FormData();
    formData.append("file", file);
    if (region) {
        formData.append("region", region);
    }
    const query = new URLSearchParams();
    if (headerRow !== 1) {
        query.set("header_row", headerRow);
    }
    if (report) {
        query.set("download_errors", "true");
    }
    if (year) query.set("year", year);
    if (includeYears) query.set("include_years", "true");
    const url = query.size ? `${path}?${query}` : path;
    return checked(await fetch(url, { method: "POST", body: formData, signal }));
}

function reportFailure(element, error, fallback) {
    showStatus(element, error instanceof TypeError ? fallback : error.message, "error");
}

async function loadDataset(file, source = null, preset = null) {
    const request = startRequest();
    const { signal } = request;
    selectedFile = file;
    datasetYears = {};
    setRegions();
    setYears();
    downloadErrors.hidden = true;
    clearPassport();
    let openPreset = false;

    try {
        if (source) {
            fileName.textContent = source.label;
            showStatus(fileStatus, "Загружаем таблицу…");
            const response = await checked(await fetch(source.path, { signal }), source.failure);
            file = new File([await response.blob()], source.filename, { type: "text/csv" });
            const mode = response.headers.get("X-Regional-Source");
            if (mode) regionalOrigins.set(file, mode);
            const supplement = response.headers.get("X-Supplement-Source");
            if (supplement) supplementOrigins.set(file, supplement);
        }
        if (signal.aborted) {
            return;
        }
        selectedFile = file;
        fileName.textContent = file.name;
        if (!/\.(csv|xlsx)$/i.test(file.name)) {
            throw new Error("Выберите файл с расширением .csv или .xlsx.");
        }

        if (source) {
            headerRowInput.value = "1";
        }
        const headerRow = headerRowInput.valueAsNumber;
        if (!Number.isSafeInteger(headerRow) || headerRow < 1) {
            throw new Error("Укажите положительный целый номер строки заголовка.");
        }
        showStatus(fileStatus, "Читаем таблицу…");
        const regional = regionalOrigins.get(file);
        const includeYears = regional === "github" || regional === "github-snapshot";
        const response = await postTable("/ui/clean", signal, { file, headerRow, includeYears });
        const data = await response.json();
        if (signal.aborted) {
            return;
        }

        datasetHeaderRow = headerRow;
        datasetYears = data.years ?? {};
        downloadErrors.hidden = data.error_count === 0;
        const errorCount = numberFormat.format(data.error_count);
        if (!data.regions.length) {
            setRegions([], "В таблице нет доступных регионов");
            showStatus(fileStatus, `Нет записей для расчёта. Строк с ошибками — ${errorCount}.`, "error");
        } else {
            setRegions(data.regions, "Выберите регион");
            if (regional && data.regions.length === 1) regionSelect.value = data.regions[0];
            if (preset && data.regions.includes(preset.region)) {
                regionSelect.value = preset.region;
                openPreset = true;
            }
            setYears();
            if (openPreset && datasetYears[preset.region]?.includes(Number(preset.year))) {
                yearSelect.value = preset.year;
            }
            const origin = regional === "github" ? "Таблицы Росстата с GitHub. "
                : regional === "github-snapshot" ? "Сохранённая копия таблиц с GitHub. " : "";
            const recordCount = numberFormat.format(data.record_count);
            const extra = supplementOrigins.get(file) === "snapshot" ? "Дополнительные показатели взяты из сохранённой копии. " : "";
            showStatus(fileStatus, `${origin}${extra}Записей для расчёта — ${recordCount}, строк с ошибками — ${errorCount}.`, "success");
        }
    } catch (error) {
        if (!signal.aborted) {
            reportFailure(fileStatus, error, source?.failure ?? "Не удалось прочитать таблицу. Попробуйте ещё раз.");
        }
    } finally {
        finishRequest(request);
    }
    if (openPreset && !signal.aborted) passportForm.requestSubmit();
}

fileInput.addEventListener("change", () => {
    const [file] = fileInput.files;
    // Сброс позволяет повторно загрузить тот же файл, если его исправили.
    fileInput.value = "";
    if (file) loadDataset(file);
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
    const [file] = event.dataTransfer.files;
    if (file) loadDataset(file);
});

demoButton.addEventListener("click", () => loadDataset(null, {
    path: "/example-wide.csv",
    filename: "example_rosstat_wide.csv",
    label: "Пример Росстата",
    failure: "Не удалось загрузить пример Росстата.",
}));

githubButton.addEventListener("click", () => loadDataset(null, githubSource));

headerRowInput.addEventListener("change", () => {
    if (selectedFile) loadDataset(selectedFile);
});

function resetResult() {
    cancelRequests();
    clearPassport();
    submitButton.disabled = !regionSelect.value;
}

regionSelect.addEventListener("change", () => {
    setYears();
    resetResult();
});
yearSelect.addEventListener("change", resetResult);

passportForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const region = regionSelect.value;
    if (!selectedFile || !region) return;

    const request = startRequest();
    const { signal } = request;
    clearPassport();
    submitButton.disabled = true;
    showStatus(appMessage, "Считаем показатели…");

    try {
        const response = await postTable("/ui/passport", signal, { region, year: yearSelect.value });
        const html = await response.text();
        if (signal.aborted) return;

        // Фрагмент сформирован сервером. Текст из таблицы экранируется в шаблоне.
        passportResult.innerHTML = html;
        emptyState.hidden = true;
        passportResult.hidden = false;
        showStatus(appMessage, `Паспорт региона «${region}» готов.`, "success");
    } catch (error) {
        if (!signal.aborted) {
            reportFailure(appMessage, error, "Не удалось рассчитать паспорт. Попробуйте ещё раз.");
        }
    } finally {
        finishRequest(request);
    }
});

async function download(path, filename, options) {
    activeDownload?.abort();
    const request = new AbortController();
    const { signal } = request;
    activeDownload = request;

    try {
        const response = await postTable(path, signal, options);
        const blob = await response.blob();
        if (signal.aborted) return;

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = filename;
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
        if (!signal.aborted) {
            reportFailure(appMessage, error, "Не удалось скачать файл. Попробуйте ещё раз.");
        }
    } finally {
        if (activeDownload === request) activeDownload = null;
    }
}

passportResult.addEventListener("click", (event) => {
    if (event.target.closest("#download-passport") && !passportResult.hidden) {
        download("/ui/passport.csv", "passport.csv", { region: regionSelect.value, year: yearSelect.value });
    }
});

downloadErrors.addEventListener("click", () => {
    if (!downloadErrors.hidden) {
        download("/clean", "row-errors.json", { report: true });
    }
});

const preset = new URLSearchParams(location.search);
if (preset.has("region")) {
    loadDataset(null, githubSource, { region: preset.get("region"), year: preset.get("year") });
}
