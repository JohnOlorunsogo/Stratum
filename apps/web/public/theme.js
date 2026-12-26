// Before first paint, so a chosen theme never flashes
const theme = localStorage.getItem("theme");
if (theme) document.documentElement.dataset.theme = theme;
