const grid = document.querySelector("#region-tiles");
const search = document.querySelector("#map-search");
const searchInput = document.querySelector("#map-region-search");
const regionName = document.querySelector("#map-region-name");
const regionValue = document.querySelector("#map-region-value");
const regionChange = document.querySelector("#map-region-change");
const regionRank = document.querySelector("#map-region-rank");
const regionSource = document.querySelector("#map-region-source");
const passportLink = document.querySelector("#map-passport-link");
const regionField = document.querySelector("#map-selected-region");
const yearField = document.querySelector("#map-year");

let selected = grid.querySelector('[aria-pressed="true"]');

function showRegion(tile) {
    selected.setAttribute("aria-pressed", "false");
    selected = tile;
    selected.setAttribute("aria-pressed", "true");
    regionName.textContent = tile.dataset.region;
    regionValue.textContent = tile.dataset.value;
    regionChange.textContent = tile.dataset.change;
    regionRank.textContent = tile.dataset.rank;
    regionSource.textContent = tile.dataset.source;
    regionSource.hidden = !tile.dataset.source;
    regionField.value = tile.dataset.region;
    const region = tile.dataset.passportRegion;
    passportLink.hidden = !region;
    if (region) {
        const query = new URLSearchParams({ region, year: yearField.value });
        passportLink.href = `/?${query}`;
    }
}

grid.addEventListener("click", (event) => {
    const tile = event.target.closest(".region-tile");
    if (tile) showRegion(tile);
});

function searchKey(value) {
    return value.trim().toLocaleLowerCase("ru-RU").replaceAll("ё", "е");
}

search.hidden = false;
searchInput.addEventListener("input", () => searchInput.setCustomValidity(""));
search.addEventListener("submit", (event) => {
    event.preventDefault();
    const query = searchKey(searchInput.value);
    const tiles = Array.from(grid.querySelectorAll(".region-tile"));
    const tile = tiles.find(item => searchKey(item.dataset.region) === query || searchKey(item.dataset.code) === query);
    if (!tile) {
        searchInput.setCustomValidity("Выберите регион из списка или введите сокращение с карты.");
        searchInput.reportValidity();
        return;
    }
    showRegion(tile);
    tile.scrollIntoView({ block: "nearest", inline: "nearest" });
    tile.focus({ preventScroll: true });
});
