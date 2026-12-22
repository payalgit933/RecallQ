/* RecallQ — document preview: jump to the matching chunk, step between matches. */

document.addEventListener("DOMContentLoaded", () => {
    const container = document.querySelector(".preview-container");
    const matches = [...document.querySelectorAll(".chunk-item.has-match")];
    let current = -1;

    function show(index) {
        if (!matches.length) return;
        current = (index + matches.length) % matches.length;
        matches.forEach(item => item.classList.remove("focused"));
        matches[current].classList.add("focused");
        matches[current].scrollIntoView({ behavior: "smooth", block: "center" });
    }

    const focusChunk = Number(container.dataset.focusChunk);
    const focused = document.getElementById(`chunk-${focusChunk}`);
    if (focused) {
        focused.scrollIntoView({ block: "center" });
        current = matches.indexOf(focused);
    }

    const next = document.getElementById("nextMatch");
    const prev = document.getElementById("prevMatch");
    if (next) next.addEventListener("click", () => show(current + 1));
    if (prev) prev.addEventListener("click", () => show(current - 1));

    // Show the processing time in the reader's own time zone.
    document.querySelectorAll("time[data-local-time]").forEach(element => {
        const date = new Date(element.getAttribute("datetime"));
        if (!isNaN(date)) element.textContent = date.toLocaleString();
    });
});
