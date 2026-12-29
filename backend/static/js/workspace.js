/* =====================================================================
   RecallQ workspace
   Search · Dashboard · Upload · Memories · History · Timeline
   Plain JavaScript, no frameworks.
   ===================================================================== */

document.addEventListener("DOMContentLoaded", () => {

    const $ = id => document.getElementById(id);
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

    // =================================================================
    // HELPERS
    // =================================================================

    function escapeHtml(value) {
        return String(value ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }

    /** Escape text and wrap server-computed [start, end) spans in <mark>. */
    function markSpans(text, spans) {
        // Python offsets count code points; Array.from splits the same way
        // (a JS string index would count emoji as two units).
        const chars = Array.from(String(text || ""));
        const piece = (from, to) => chars.slice(from, to).join("");
        let html = "";
        let cursor = 0;
        (spans || []).forEach(([start, end]) => {
            if (start < cursor || end > chars.length) return;
            html += escapeHtml(piece(cursor, start));
            html += `<mark>${escapeHtml(piece(start, end))}</mark>`;
            cursor = end;
        });
        return html + escapeHtml(piece(cursor));
    }

    const TZ_OFFSET = -new Date().getTimezoneOffset(); // minutes east of UTC

    /** Returns a function that tells whether a response is still the latest. */
    function latestOnly() {
        let sequence = 0;
        return () => {
            const mine = ++sequence;
            return () => mine === sequence;
        };
    }

    function formatSize(bytes) {
        if (!bytes || bytes <= 0) return "0 B";
        if (bytes < 1024) return `${bytes} B`;
        if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
        return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    }

    function formatNumber(value) {
        return Number(value || 0).toLocaleString();
    }

    function plural(count, word, many) {
        return `${formatNumber(count)} ${count === 1 ? word : (many || word + "s")}`;
    }

    function relativeTime(iso) {
        if (!iso) return "";
        const date = new Date(iso);
        if (isNaN(date)) return "";
        const minutes = Math.round((Date.now() - date) / 60000);
        const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        if (minutes < 1) return "Just now";
        if (minutes < 60) return `${minutes} min ago`;
        const today = new Date();
        const yesterday = new Date(Date.now() - 86400000);
        if (date.toDateString() === today.toDateString()) return `Today · ${time}`;
        if (date.toDateString() === yesterday.toDateString()) return `Yesterday · ${time}`;
        return date.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) + ` · ${time}`;
    }

    function dayLabel(iso) {
        const date = new Date(iso);
        const today = new Date();
        const yesterday = new Date(Date.now() - 86400000);
        if (date.toDateString() === today.toDateString()) return "Today";
        if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
        return date.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    }

    const IMAGE_EXT = [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"];

    function typeLabel(extension) {
        return (extension || "").replace(".", "").toUpperCase() || "FILE";
    }

    function fileIcon(extension) {
        if (IMAGE_EXT.includes(extension)) return "🖼️";
        if (extension === ".pdf") return "📄";
        if (extension === ".docx") return "📃";
        return "📝";
    }

    function previewUrl(storedName, query, chunk) {
        const params = new URLSearchParams();
        const hasChunk = chunk !== undefined && chunk !== null;
        if (query) params.set("q", query);
        if (hasChunk) params.set("chunk", chunk);
        const qs = params.toString();
        return `/preview/${encodeURIComponent(storedName)}` +
            (qs ? `?${qs}` : "") + (hasChunk ? `#chunk-${chunk}` : "");
    }

    /** fetch wrapper: JSON, CSRF header, friendly errors, 401 -> login. */
    async function api(url, options = {}) {
        const headers = Object.assign(
            { "X-Requested-With": "fetch", "Accept": "application/json" },
            options.headers || {}
        );
        const method = (options.method || "GET").toUpperCase();
        if (method !== "GET") headers["X-CSRF-Token"] = csrfToken;
        if (options.json !== undefined) {
            headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(options.json);
        }

        let response;
        try {
            response = await fetch(url, { ...options, method, headers, credentials: "same-origin" });
        } catch {
            throw new Error("Cannot reach RecallQ. Check your connection and try again.");
        }

        if (response.status === 401) {
            window.location.href = `/login?next=${encodeURIComponent(location.pathname)}`;
            throw new Error("Please sign in again.");
        }

        let data = {};
        try { data = await response.json(); } catch { /* non-JSON error page */ }

        if (!response.ok && response.status !== 207) {
            throw new Error(data.error || `Request failed (${response.status}).`);
        }
        return { status: response.status, data };
    }

    // ---------------------------------------------------------------- toasts

    function toast(message, kind = "info", timeout = 5000) {
        const region = $("toastRegion");
        const item = document.createElement("div");
        item.className = `toast ${kind}`;
        item.setAttribute("role", kind === "error" ? "alert" : "status");
        const icon = { success: "✓", error: "!", info: "i", warning: "!" }[kind] || "i";
        item.innerHTML = `<span class="toast-icon" aria-hidden="true">${icon}</span><span></span>
            <button type="button" class="toast-close" aria-label="Dismiss">×</button>`;
        item.children[1].textContent = message;
        item.querySelector(".toast-close").addEventListener("click", () => item.remove());
        region.appendChild(item);
        if (timeout) setTimeout(() => item.remove(), timeout);
    }

    function emptyState(container, title, message, action) {
        container.innerHTML = `
            <div class="empty-state">
                <div class="empty-icon" aria-hidden="true">✧</div>
                <h3>${escapeHtml(title)}</h3>
                <p>${escapeHtml(message)}</p>
                ${action ? `<button type="button" class="empty-upload-button">${escapeHtml(action)}</button>` : ""}
            </div>`;
        const button = container.querySelector(".empty-upload-button");
        if (button) button.addEventListener("click", openFilePicker);
    }

    function renderPager(nav, page, pages, onChange) {
        nav.innerHTML = "";
        if (pages <= 1) { nav.hidden = true; return; }
        nav.hidden = false;

        const make = (label, target, disabled, current) => {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = label;
            button.disabled = disabled;
            if (current) {
                button.className = "current";
                button.setAttribute("aria-current", "page");
            }
            button.addEventListener("click", () => onChange(target));
            nav.appendChild(button);
        };

        make("← Prev", page - 1, page <= 1);
        const start = Math.max(1, page - 2);
        const end = Math.min(pages, start + 4);
        for (let p = start; p <= end; p++) make(String(p), p, false, p === page);
        make("Next →", page + 1, page >= pages);
    }

    // =================================================================
    // NAVIGATION & USER MENU
    // =================================================================

    const navLinks = [...document.querySelectorAll(".workspace-nav .nav-link")];
    const observer = new IntersectionObserver(entries => {
        entries.forEach(entry => {
            if (!entry.isIntersecting) return;
            navLinks.forEach(link =>
                link.classList.toggle("active", link.dataset.section === entry.target.id)
            );
        });
    }, { rootMargin: "-40% 0px -55% 0px" });
    navLinks.forEach(link => {
        const section = $(link.dataset.section);
        if (section) observer.observe(section);
    });

    const menuButton = $("userMenuButton");
    const menuPanel = $("userMenuPanel");
    menuButton.addEventListener("click", event => {
        event.stopPropagation();
        const open = menuPanel.hidden;
        menuPanel.hidden = !open;
        menuButton.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("click", event => {
        if (!menuPanel.hidden && !menuPanel.contains(event.target)) {
            menuPanel.hidden = true;
            menuButton.setAttribute("aria-expanded", "false");
        }
    });
    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !menuPanel.hidden) {
            menuPanel.hidden = true;
            menuButton.setAttribute("aria-expanded", "false");
            menuButton.focus();
        }
    });

    // Flash messages rendered by the server (e.g. after registration).
    try {
        JSON.parse($("initialFlashes").textContent || "[]").forEach(([kind, message]) =>
            toast(message, kind === "error" ? "error" : "success", 8000)
        );
    } catch { /* ignore */ }

    // =================================================================
    // UPLOAD
    // =================================================================

    const fileInput = $("fileInput");
    const uploadArea = $("uploadArea");

    function openFilePicker() { fileInput.click(); }

    $("uploadTrigger").addEventListener("click", openFilePicker);
    $("browseFiles").addEventListener("click", openFilePicker);
    fileInput.addEventListener("change", () => uploadFiles(fileInput.files));

    ["dragenter", "dragover"].forEach(name => uploadArea.addEventListener(name, event => {
        event.preventDefault();
        uploadArea.classList.add("drag-over");
    }));
    ["dragleave", "drop"].forEach(name => uploadArea.addEventListener(name, event => {
        event.preventDefault();
        uploadArea.classList.remove("drag-over");
    }));
    uploadArea.addEventListener("drop", event => uploadFiles(event.dataTransfer.files));

    const MAX_FILE_BYTES = 25 * 1024 * 1024;
    const MAX_REQUEST_BYTES = 100 * 1024 * 1024;
    const MAX_FILES_PER_UPLOAD = 50;

    function uploadFiles(fileList) {
        const files = Array.from(fileList || []);
        if (!files.length) return;

        const tooBig = files.filter(file => file.size > MAX_FILE_BYTES);
        let accepted = files.filter(file => file.size <= MAX_FILE_BYTES);
        tooBig.forEach(file => toast(`${file.name} is larger than 25 MB and was skipped.`, "error"));
        if (!accepted.length) return;

        if (accepted.length > MAX_FILES_PER_UPLOAD) {
            toast(`Upload at most ${MAX_FILES_PER_UPLOAD} files at a time.`, "error");
            return;
        }
        const totalBytes = accepted.reduce((sum, file) => sum + file.size, 0);
        if (totalBytes > MAX_REQUEST_BYTES) {
            toast("Selected files exceed the 100 MB total upload limit. Upload fewer files at a time.", "error");
            return;
        }

        const form = new FormData();
        accepted.forEach(file => form.append("files", file));

        const progress = $("uploadProgress");
        const bar = $("uploadProgressBar");
        const text = $("uploadProgressText");
        const percent = $("uploadProgressPercent");
        progress.hidden = false;
        bar.style.width = "0%";
        text.textContent = `Uploading ${plural(accepted.length, "file")}…`;
        percent.textContent = "0%";
        $("uploadResults").innerHTML = "";

        // XMLHttpRequest gives upload progress, fetch does not.
        const request = new XMLHttpRequest();
        request.open("POST", "/upload");
        request.setRequestHeader("X-CSRF-Token", csrfToken);
        request.setRequestHeader("X-Requested-With", "fetch");
        request.setRequestHeader("Accept", "application/json");

        request.upload.addEventListener("progress", event => {
            if (!event.lengthComputable) return;
            const value = Math.round((event.loaded / event.total) * 100);
            bar.style.width = `${value}%`;
            percent.textContent = `${value}%`;
            if (value >= 100) {
                text.textContent = "Extracting text, running OCR and indexing…";
                percent.textContent = "";
                bar.classList.add("indeterminate");
            }
        });

        request.addEventListener("load", () => {
            bar.classList.remove("indeterminate");
            progress.hidden = true;
            fileInput.value = "";

            if (request.status === 401) {
                window.location.href = "/login?next=/workspace";
                return;
            }
            let data = {};
            try { data = JSON.parse(request.responseText); } catch { /* ignore */ }

            if (!data.results) {
                toast(data.error || `Upload failed (${request.status}).`, "error", 9000);
                return;
            }
            showUploadResults(data);
            refreshAfterChange();
        });

        request.addEventListener("error", () => {
            progress.hidden = true;
            bar.classList.remove("indeterminate");
            toast("Upload failed: the server could not be reached.", "error", 9000);
        });

        request.send(form);
    }

    function showUploadResults(data) {
        const list = $("uploadResults");
        list.innerHTML = "";
        const labels = { processed: "Saved", duplicate: "Already saved", failed: "Not saved" };

        data.results.forEach(result => {
            const item = document.createElement("li");
            item.className = `upload-result ${result.status}`;
            item.innerHTML = `
                <span class="status-pill ${result.status}">${labels[result.status]}</span>
                <strong></strong>
                <small></small>
                ${result.stored_name && result.status !== "failed"
                    ? `<a href="${previewUrl(result.stored_name)}" target="_blank" rel="noopener">Open</a>` : ""}`;
            item.querySelector("strong").textContent = result.name;
            item.querySelector("small").textContent = result.message;
            list.appendChild(item);
        });

        const summary = data.summary;
        const kind = summary.failed && !(summary.processed + summary.duplicate) ? "error"
            : summary.failed ? "warning" : "success";
        toast(data.message, kind);
    }

    // =================================================================
    // SEARCH
    // =================================================================

    const searchInput = $("memorySearch");
    const searchState = { query: "", page: 1, focused: -1, lastResults: [] };
    let liveTimer = null;
    let searchSequence = 0;

    function searchFilters() {
        return {
            type: $("filterType").value,
            from: $("filterFrom").value,
            to: $("filterTo").value,
            sort: $("filterSort").value,
        };
    }

    async function runSearch({ save = false, page = 1 } = {}) {
        const query = searchInput.value.trim();
        const results = $("searchResults");

        if (!query) {
            results.hidden = true;
            return;
        }

        const filters = searchFilters();
        if (filters.from && filters.to && filters.from > filters.to) {
            toast("The 'from' date must be before the 'to' date.", "error");
            return;
        }

        const sequence = ++searchSequence;
        searchState.query = query;
        searchState.page = page;
        results.hidden = false;
        $("searchLoading").hidden = false;
        $("searchResultCount").textContent = "Searching…";

        const payload = {
            query, page, per_page: 10, ...filters, save_history: save, tz_offset: TZ_OFFSET,
        };

        try {
            let response;
            if (save) {
                response = await api("/search", { method: "POST", json: payload });
            } else {
                const params = new URLSearchParams({ q: query, page, per_page: 10, tz_offset: TZ_OFFSET });
                Object.entries(filters).forEach(([key, value]) => value && params.set(key, value));
                response = await api(`/search?${params}`);
            }
            if (sequence !== searchSequence) return; // a newer search replaced this one
            renderSearchResults(response.data);
            if (save) {
                loadHistory(true);
                loadDashboard();
                if (timelineState.kind !== "documents") loadTimeline(true);
            }
        } catch (error) {
            if (sequence !== searchSequence) return;
            $("searchResultsList").innerHTML =
                `<li class="search-no-results error">${escapeHtml(error.message)}</li>`;
            $("searchResultCount").textContent = "";
        } finally {
            if (sequence === searchSequence) $("searchLoading").hidden = true;
        }
    }

    function renderSearchResults(data) {
        const list = $("searchResultsList");
        const meta = $("searchMeta");
        list.innerHTML = "";
        meta.innerHTML = "";
        searchState.focused = -1;
        searchState.lastResults = data.results || [];

        const total = data.total_results || 0;
        $("searchResultCount").textContent = total
            ? `${plural(total, "matching memory", "matching memories")}${data.pages > 1 ? ` · page ${data.page} of ${data.pages}` : ""}`
            : "No matches";

        const parsed = data.parsed || {};
        const chips = [];
        (parsed.phrases || []).forEach(p => chips.push(`<span class="query-chip phrase">"${escapeHtml(p)}"</span>`));
        (parsed.excluded || []).forEach(p => chips.push(`<span class="query-chip excluded">without ${escapeHtml(p)}</span>`));
        if (chips.length) meta.innerHTML = `<span>Searching for</span> ${chips.join(" ")}`;

        if (!total) {
            const suggestion = data.suggestion
                ? `<p>Did you mean <button type="button" class="link-button" id="useSuggestion">${escapeHtml(data.suggestion)}</button>?</p>`
                : "";
            list.innerHTML = `
                <li class="search-no-results">
                    <strong>Nothing in your memory matches “${escapeHtml(data.query)}”.</strong>
                    ${suggestion}
                    <p>Try fewer or different words, remove filters, or add the document that contains it.</p>
                </li>`;
            const use = $("useSuggestion");
            if (use) use.addEventListener("click", () => {
                searchInput.value = data.suggestion;
                runSearch({ save: true });
            });
            $("searchPager").hidden = true;
            return;
        }

        data.results.forEach((result, index) => {
            const item = document.createElement("li");
            item.className = "search-result-item";
            item.tabIndex = -1;
            item.dataset.index = index;

            const passages = (result.passages || []).slice(1).map(passage => `
                <a class="extra-passage" href="${previewUrl(result.stored_name, searchState.query, passage.chunk_index)}" target="_blank" rel="noopener">
                    <span class="passage-label">Chunk ${passage.chunk_index + 1}</span>
                    <span>${markSpans(passage.text, passage.highlights)}</span>
                </a>`).join("");

            const isVisualOnly = result.search_type === "visual" && !result.matching_chunks;
            const ocr = result.ocr_extracted ? `<span class="mini-pill">OCR</span>` : "";
            const visual = result.search_type === "visual" ? `<span class="mini-pill">Visual</span>` : "";
            const added = result.upload_time ? ` · added ${escapeHtml(relativeTime(result.upload_time))}` : "";
            const matchMeta = isVisualOnly ? "Visual match" : plural(result.matching_chunks, "matching chunk");
            const openHref = isVisualOnly
                ? previewUrl(result.stored_name)
                : previewUrl(result.stored_name, searchState.query, result.best_chunk_index);

            item.innerHTML = `
                <div class="search-result-thumbnail" aria-hidden="true">${fileIcon(result.file_type)}</div>
                <div class="search-result-info">
                    <div class="search-result-header">
                        <strong class="result-title"></strong>
                        <span class="search-badge ${escapeHtml(result.search_type)}" title="Relevance score">
                            <span class="search-result-score">${result.relevance_score}%</span>
                            <span>${escapeHtml(result.search_type)}</span>
                        </span>
                    </div>
                    <small>${typeLabel(result.file_type)} · ${formatSize(result.size)}${added} ${ocr} ${visual}
                        · ${matchMeta}</small>
                    <div class="search-result-snippet">${markSpans(result.matching_content, result.highlights)}</div>
                    ${passages ? `<details class="more-passages"><summary>${plural(result.passages.length - 1, "more passage")}</summary>${passages}</details>` : ""}
                    <div class="search-result-explanation">
                        <span class="explanation-icon" aria-hidden="true">💡</span>
                        <span><strong>Why this matched:</strong> ${escapeHtml(result.reason)}</span>
                    </div>
                </div>
                <a class="search-result-preview" target="_blank" rel="noopener"
                   href="${openHref}">
                    ${isVisualOnly ? "Open memory" : "Open at match"}
                </a>`;
            item.querySelector(".result-title").textContent = result.document_name;
            item.addEventListener("click", event => {
                if (event.target.closest("a, summary, button")) return;
                focusResult(index);
            });
            list.appendChild(item);
        });

        renderPager($("searchPager"), data.page, data.pages, page => {
            runSearch({ page });
            $("search").scrollIntoView({ behavior: "smooth" });
        });
    }

    function focusResult(index) {
        const items = [...$("searchResultsList").querySelectorAll(".search-result-item")];
        if (!items.length) return;
        index = Math.max(0, Math.min(index, items.length - 1));
        items.forEach(item => item.classList.remove("focused"));
        items[index].classList.add("focused");
        items[index].focus();
        searchState.focused = index;
    }

    $("searchForm").addEventListener("submit", event => {
        event.preventDefault();
        clearTimeout(liveTimer);
        runSearch({ save: true });
    });

    searchInput.addEventListener("input", () => {
        clearTimeout(liveTimer);
        if (!searchInput.value.trim()) {
            $("searchResults").hidden = true;
            return;
        }
        liveTimer = setTimeout(() => runSearch({ save: false }), 350);
    });

    searchInput.addEventListener("keydown", event => {
        if (event.key === "ArrowDown" && searchState.lastResults.length) {
            event.preventDefault();
            focusResult(0);
        }
    });

    $("searchResultsList").addEventListener("keydown", event => {
        if (event.key === "ArrowDown") {
            event.preventDefault();
            focusResult(searchState.focused + 1);
        } else if (event.key === "ArrowUp") {
            event.preventDefault();
            if (searchState.focused <= 0) searchInput.focus();
            else focusResult(searchState.focused - 1);
        } else if (event.key === "Enter" && event.target.classList.contains("search-result-item")) {
            event.preventDefault();
            const link = event.target.querySelector(".search-result-preview");
            if (link) window.open(link.href, "_blank", "noopener");
        }
    });

    ["filterType", "filterFrom", "filterTo", "filterSort"].forEach(id =>
        $(id).addEventListener("change", () => {
            if (searchInput.value.trim()) runSearch({ save: false });
        })
    );

    $("clearFilters").addEventListener("click", () => {
        $("filterType").value = "";
        $("filterFrom").value = "";
        $("filterTo").value = "";
        $("filterSort").value = "relevance";
        if (searchInput.value.trim()) runSearch({ save: false });
    });

    function setSearch(query) {
        searchInput.value = query;
        $("search").scrollIntoView({ behavior: "smooth", block: "start" });
        runSearch({ save: false });
    }

    // =================================================================
    // DASHBOARD
    // =================================================================

    async function loadDashboard() {
        try {
            // Count activity per day in the browser's time zone.
            const { data } = await api(`/api/stats?tz_offset=${TZ_OFFSET}`);
            renderStats(data);
            renderActivity(data.activity);
            renderProcessing(data);
            renderRecentDocuments(data.recent_documents);
            renderRecentSearches(data.recent_searches);
            renderSuggestions(data.recent_searches);
            updateCategoryCounts(data);
        } catch (error) {
            $("statGrid").innerHTML = `<p class="panel-error">${escapeHtml(error.message)}</p>`;
        } finally {
            $("statGrid").setAttribute("aria-busy", "false");
        }
    }

    function renderStats(stats) {
        const tiles = [
            ["Document memories", formatNumber(stats.documents),
                stats.ocr_documents ? `${formatNumber(stats.ocr_documents)} read with OCR` : "PDF, Word, text & images"],
            ["Searchable chunks", formatNumber(stats.chunks), "passages ready to retrieve"],
            ["Words remembered", formatNumber(stats.words), "across all memories"],
            ["Stored text", formatSize(stats.stored_text_bytes),
                `from ${formatSize(stats.original_bytes_processed)} of original files`],
            ["Searches", formatNumber(stats.searches.total),
                `${formatNumber(stats.searches.last_7_days)} in the last 7 days`],
        ];
        $("statGrid").innerHTML = tiles.map(([label, value, note]) => `
            <div class="stat-tile">
                <span class="stat-label">${escapeHtml(label)}</span>
                <strong class="stat-value">${escapeHtml(value)}</strong>
                <small class="stat-note">${escapeHtml(note)}</small>
            </div>`).join("");
    }

    function renderActivity(days) {
        const chart = $("activityChart");
        const max = Math.max(1, ...days.map(d => Math.max(d.documents, d.searches)));
        const total = days.reduce((sum, d) => sum + d.documents + d.searches, 0);

        if (!total) {
            chart.innerHTML = `<p class="chart-empty">No documents or searches in the last 14 days yet.</p>`;
        } else {
            // Draw at the real pixel width so text is not stretched.
            const width = Math.max(320, Math.round(chart.clientWidth || 640));
            const height = 190, padTop = 18, padBottom = 26, padLeft = 28;
            const plotHeight = height - padTop - padBottom;
            const slot = (width - padLeft) / days.length;
            const barWidth = Math.max(4, Math.min(14, slot / 2 - 4));
            const y = value => padTop + plotHeight - (value / max) * plotHeight;
            const ticks = [...new Set([0, Math.ceil(max / 2), max])];

            let svg = `<svg viewBox="0 0 ${width} ${height}" role="img"
                aria-label="Documents added and searches saved per day for the last 14 days">`;
            ticks.forEach(t => {
                svg += `<line class="grid" x1="${padLeft}" x2="${width}" y1="${y(t)}" y2="${y(t)}"/>
                        <text class="axis" x="${padLeft - 6}" y="${y(t) + 4}" text-anchor="end">${t}</text>`;
            });

            days.forEach((day, i) => {
                const x0 = padLeft + i * slot + slot / 2;
                const date = new Date(day.date + "T00:00:00");
                const label = date.toLocaleDateString([], { day: "numeric", month: "short" });
                const tip = `${label}: ${plural(day.documents, "document")}, ${plural(day.searches, "search", "searches")}`;
                [["documents", -1], ["searches", 1]].forEach(([key, side]) => {
                    const value = day[key];
                    if (!value) return;
                    const x = side < 0 ? x0 - barWidth - 1 : x0 + 1;
                    const top = y(value);
                    const h = padTop + plotHeight - top;
                    // Rounded data end, square baseline.
                    const r = Math.min(4, barWidth / 2, h);
                    svg += `<path class="bar ${key}" d="M${x},${padTop + plotHeight} V${top + r}
                        Q${x},${top} ${x + r},${top} H${x + barWidth - r} Q${x + barWidth},${top} ${x + barWidth},${top + r}
                        V${padTop + plotHeight} Z"/>`;
                });
                svg += `<rect class="hit" x="${padLeft + i * slot}" y="${padTop}" width="${slot}" height="${plotHeight}"
                        data-tip="${escapeHtml(tip)}"><title>${escapeHtml(tip)}</title></rect>`;
                // Label every other day, always including today (the last bar).
                const labelEvery = width < 500 ? 3 : 2;
                if ((days.length - 1 - i) % labelEvery === 0) {
                    svg += `<text class="axis" x="${x0}" y="${height - 8}" text-anchor="middle">${escapeHtml(label)}</text>`;
                }
            });
            svg += `<line class="baseline" x1="${padLeft}" x2="${width}" y1="${padTop + plotHeight}" y2="${padTop + plotHeight}"/></svg>
                    <div class="chart-tooltip" hidden></div>`;
            chart.innerHTML = svg;

            const tooltip = chart.querySelector(".chart-tooltip");
            chart.querySelectorAll(".hit").forEach(hit => {
                hit.addEventListener("mouseenter", () => {
                    tooltip.textContent = hit.dataset.tip;
                    tooltip.hidden = false;
                    hit.classList.add("active");
                });
                hit.addEventListener("mousemove", event => {
                    const box = chart.getBoundingClientRect();
                    tooltip.style.left = `${event.clientX - box.left + 12}px`;
                    tooltip.style.top = `${event.clientY - box.top - 10}px`;
                });
                hit.addEventListener("mouseleave", () => {
                    tooltip.hidden = true;
                    hit.classList.remove("active");
                });
            });
        }

        $("activityTable").innerHTML = `
            <table>
                <thead><tr><th scope="col">Day</th><th scope="col">Documents added</th><th scope="col">Searches saved</th></tr></thead>
                <tbody>${days.map(d => `<tr><td>${escapeHtml(d.date)}</td><td>${d.documents}</td><td>${d.searches}</td></tr>`).join("")}</tbody>
            </table>`;
    }

    function renderProcessing(stats) {
        const p = stats.processing_30_days;
        $("processingSummary").innerHTML = `
            <li><span class="status-pill processed">✓ Saved</span><strong>${formatNumber(p.processed)}</strong></li>
            <li><span class="status-pill duplicate">≡ Already saved</span><strong>${formatNumber(p.duplicate)}</strong></li>
            <li><span class="status-pill failed">! Not saved</span><strong>${formatNumber(p.failed)}</strong></li>`;

        const list = $("recentProcessing");
        list.innerHTML = "";
        if (!stats.recent_processing.length) {
            list.innerHTML = `<li class="mini-empty">Nothing uploaded yet.</li>`;
            return;
        }
        stats.recent_processing.forEach(event => {
            const item = document.createElement("li");
            item.innerHTML = `<span class="dot ${event.status}" aria-hidden="true"></span>
                <div><strong></strong><small></small></div>`;
            item.querySelector("strong").textContent = event.file_name;
            item.querySelector("small").textContent = `${relativeTime(event.created_at)} · ${event.message || event.status}`;
            list.appendChild(item);
        });
    }

    function renderRecentDocuments(documents) {
        const list = $("recentDocuments");
        list.innerHTML = "";
        if (!documents.length) {
            list.innerHTML = `<li class="mini-empty">Add your first document to start your memory.</li>`;
            return;
        }
        documents.forEach(doc => {
            const item = document.createElement("li");
            item.innerHTML = `<span class="mini-icon" aria-hidden="true">${fileIcon(doc.extension)}</span>
                <div><a target="_blank" rel="noopener" href="${previewUrl(doc.stored_name)}"></a>
                <small>${typeLabel(doc.extension)} · ${plural(doc.word_count, "word")} · ${escapeHtml(relativeTime(doc.upload_time))}</small></div>`;
            item.querySelector("a").textContent = doc.name;
            list.appendChild(item);
        });
    }

    function renderRecentSearches(searches) {
        const list = $("recentSearches");
        list.innerHTML = "";
        if (!searches.length) {
            list.innerHTML = `<li class="mini-empty">Your searches will appear here.</li>`;
            return;
        }
        searches.forEach(search => {
            const item = document.createElement("li");
            item.innerHTML = `<span class="mini-icon" aria-hidden="true">⌕</span>
                <div><button type="button" class="link-button"></button>
                <small>${search.result_count ?? "?"} result(s) · ${escapeHtml(relativeTime(search.searched_at))}</small></div>`;
            const button = item.querySelector("button");
            button.textContent = search.query;
            button.addEventListener("click", () => setSearch(search.query));
            list.appendChild(item);
        });
    }

    function renderSuggestions(searches) {
        const box = $("searchSuggestions");
        box.querySelectorAll(".suggestion").forEach(el => el.remove());
        const unique = [...new Set(searches.map(s => s.query))].slice(0, 4);
        box.hidden = !unique.length;
        unique.forEach(query => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "suggestion";
            button.textContent = query;
            button.addEventListener("click", () => setSearch(query));
            box.appendChild(button);
        });
    }

    function updateCategoryCounts(stats) {
        const byType = stats.by_type || {};
        const count = exts => exts.reduce((sum, ext) => sum + (byType[ext] || 0), 0);
        $("countAll").textContent = plural(stats.documents, "memory", "memories");
        $("countDocument").textContent = plural(count([".pdf", ".docx", ".txt", ".md"]), "document");
        $("countImage").textContent = plural(count(IMAGE_EXT), "image");
        $("countPdf").textContent = plural(count([".pdf"]), "PDF");
    }

    $("refreshDashboard").addEventListener("click", loadDashboard);

    // =================================================================
    // DOCUMENT MEMORIES
    // =================================================================

    const filesState = { type: "", q: "", sort: "newest", page: 1, selected: new Map(), items: [] };
    const filesRequest = latestOnly();
    let filterTimer = null;

    async function loadFiles() {
        const list = $("filesList");
        const isLatest = filesRequest();
        $("filesLoading").hidden = false;
        try {
            const params = new URLSearchParams({
                type: filesState.type, q: filesState.q, sort: filesState.sort,
                page: filesState.page, per_page: 12,
            });
            const { data } = await api(`/files?${params}`);
            if (!isLatest()) return; // a newer filter/page request replaced this one
            if (data.page > data.pages && data.total) {
                // The page became empty (e.g. after deleting); show the last page.
                filesState.page = data.pages;
                return loadFiles();
            }
            filesState.items = data.items;
            $("fileCount").textContent = plural(data.total, "memory", "memories");
            renderFiles(data);
        } catch (error) {
            if (isLatest()) list.innerHTML = `<p class="panel-error">${escapeHtml(error.message)}</p>`;
        } finally {
            if (isLatest()) $("filesLoading").hidden = true;
        }
    }

    function renderFiles(data) {
        const list = $("filesList");
        list.innerHTML = "";
        updateSelectionUi();

        if (!data.items.length) {
            if (filesState.q || filesState.type) {
                emptyState(list, "No memories match these filters", "Clear the name filter or choose another type.");
            } else {
                emptyState(list, "No memories yet", "Add a PDF, Word file, note or screenshot to make it searchable.", "Add your first document →");
            }
            $("filesPager").hidden = true;
            return;
        }

        data.items.forEach(file => {
            const row = document.createElement("div");
            row.className = "file-row";
            const checked = filesState.selected.has(file.stored_name);
            const pages = file.pages ? ` · ${plural(file.pages, "page")}` : "";
            const ocr = file.ocr_extracted ? ` · OCR (${escapeHtml(file.ocr_engine || "")})` : "";
            row.innerHTML = `
                <input type="checkbox" class="row-check" aria-label="Select ${escapeHtml(file.name)}" ${checked ? "checked" : ""}>
                <div class="file-type-icon" aria-hidden="true">${fileIcon(file.extension)}</div>
                <div class="file-row-info">
                    <strong></strong>
                    <small>${typeLabel(file.extension)} · ${formatSize(file.size)} · ${plural(file.word_count, "word")}
                        · ${plural(file.chunk_count, "chunk")}${pages}${ocr} · ${escapeHtml(relativeTime(file.upload_time))}</small>
                </div>
                <div class="file-actions">
                    <a class="file-action-button" target="_blank" rel="noopener" href="${previewUrl(file.stored_name)}">View text</a>
                    <button type="button" class="file-action-button delete-action">Delete</button>
                </div>`;
            row.querySelector("strong").textContent = file.name;
            row.querySelector(".row-check").addEventListener("change", event => {
                if (event.target.checked) filesState.selected.set(file.stored_name, file.name);
                else filesState.selected.delete(file.stored_name);
                updateSelectionUi();
            });
            row.querySelector(".delete-action").addEventListener("click", () => deleteDocuments([file]));
            list.appendChild(row);
        });

        renderPager($("filesPager"), data.page, data.pages, page => {
            filesState.page = page;
            loadFiles();
        });
    }

    function updateSelectionUi() {
        const count = filesState.selected.size;
        const button = $("deleteSelected");
        button.disabled = !count;
        button.textContent = count ? `Delete selected (${count})` : "Delete selected";
        const pageNames = filesState.items.map(i => i.stored_name);
        $("selectAllFiles").checked = pageNames.length > 0 && pageNames.every(n => filesState.selected.has(n));
    }

    async function deleteDocuments(files) {
        const names = files.map(f => f.stored_name);
        const label = files.length === 1 ? `"${files[0].name}"` : plural(files.length, "memory", "memories");
        if (!confirm(`Delete ${label}? Its extracted text and chunks are removed permanently and it will no longer appear in search.`)) return;

        try {
            const { data } = await api("/documents/delete", { method: "POST", json: { stored_names: names } });
            names.forEach(n => filesState.selected.delete(n));
            toast(data.message, "success");
            refreshAfterChange();
        } catch (error) {
            toast(error.message, "error");
        }
    }

    document.querySelectorAll(".category-card").forEach(card => {
        card.addEventListener("click", () => {
            document.querySelectorAll(".category-card").forEach(c => {
                c.classList.toggle("active", c === card);
                c.setAttribute("aria-pressed", String(c === card));
            });
            filesState.type = card.dataset.filter;
            filesState.page = 1;
            filesState.selected.clear();
            loadFiles();
        });
    });

    $("fileFilter").addEventListener("input", () => {
        clearTimeout(filterTimer);
        filterTimer = setTimeout(() => {
            filesState.q = $("fileFilter").value.trim();
            filesState.page = 1;
            filesState.selected.clear();
            loadFiles();
        }, 300);
    });

    $("fileSort").addEventListener("change", () => {
        filesState.sort = $("fileSort").value;
        filesState.page = 1;
        loadFiles();
    });

    $("selectAllFiles").addEventListener("change", event => {
        filesState.items.forEach(item => {
            if (event.target.checked) filesState.selected.set(item.stored_name, item.name);
            else filesState.selected.delete(item.stored_name);
        });
        $("filesList").querySelectorAll(".row-check").forEach(box => { box.checked = event.target.checked; });
        updateSelectionUi();
    });

    $("deleteSelected").addEventListener("click", () => {
        const selectedFiles = [...filesState.selected.entries()].map(
            ([stored_name, name]) => ({ stored_name, name })
        );
        deleteDocuments(selectedFiles);
    });

    // =================================================================
    // SEARCH HISTORY
    // =================================================================

    const historyState = { offset: 0, limit: 15 };
    const historyRequest = latestOnly();

    async function loadHistory(reset = false) {
        const list = $("searchHistoryList");
        const isLatest = historyRequest();
        if (reset) historyState.offset = 0;
        try {
            const { data } = await api(`/search-history?limit=${historyState.limit}&offset=${historyState.offset}`);
            if (!isLatest()) return; // overlapping refreshes must not append twice
            if (reset) list.innerHTML = "";

            if (!data.total) {
                list.innerHTML = `<li class="search-history-empty">No saved searches yet. Press Search or Enter to save one.</li>`;
                $("historyMore").hidden = true;
                $("clearSearchHistory").disabled = true;
                return;
            }
            $("clearSearchHistory").disabled = false;

            data.items.forEach(entry => {
                const item = document.createElement("li");
                item.className = "search-history-item";
                item.innerHTML = `
                    <button type="button" class="search-history-query" title="Search again"></button>
                    <small class="search-history-date">${escapeHtml(relativeTime(entry.searched_at))}
                        ${entry.result_count !== null ? `· ${plural(entry.result_count, "result")}` : ""}</small>
                    <button type="button" class="icon-button" aria-label="Remove this search from history">×</button>`;
                item.querySelector(".search-history-query").textContent = entry.query;
                item.querySelector(".search-history-query").addEventListener("click", () => setSearch(entry.query));
                item.querySelector(".icon-button").addEventListener("click", async () => {
                    try {
                        await api(`/search-history/${entry.id}`, { method: "DELETE" });
                        item.remove();
                        historyState.offset = Math.max(0, historyState.offset - 1);
                        if (!list.children.length) loadHistory(true);
                        loadDashboard();
                    } catch (error) {
                        toast(error.message, "error");
                    }
                });
                list.appendChild(item);
            });

            historyState.offset += data.items.length;
            $("historyMore").hidden = historyState.offset >= data.total;
        } catch (error) {
            if (isLatest()) list.innerHTML = `<li class="search-history-empty">${escapeHtml(error.message)}</li>`;
        }
    }

    $("historyMore").addEventListener("click", () => loadHistory(false));

    $("clearSearchHistory").addEventListener("click", async () => {
        if (!confirm("Delete your entire search history? This cannot be undone.")) return;
        try {
            const { data } = await api("/search-history", { method: "DELETE" });
            toast(data.message, "success");
            loadHistory(true);
            loadDashboard();
            loadTimeline(true);
        } catch (error) {
            toast(error.message, "error");
        }
    });

    // =================================================================
    // TIMELINE
    // =================================================================

    const timelineState = { kind: "all", offset: 0, lastDay: null };
    const timelineRequest = latestOnly();

    async function loadTimeline(reset = false) {
        const feed = $("timelineFeed");
        const from = $("timelineFrom").value;
        const to = $("timelineTo").value;
        if (from && to && from > to) {
            toast("The 'from' date must be before the 'to' date.", "error");
            return;
        }
        const isLatest = timelineRequest();
        const offset = reset ? 0 : timelineState.offset;
        const params = new URLSearchParams({
            kind: timelineState.kind, limit: 30, offset, tz_offset: TZ_OFFSET,
        });
        if (from) params.set("from", from);
        if (to) params.set("to", to);

        try {
            const { data } = await api(`/api/timeline?${params}`);
            if (!isLatest()) return; // a newer filter or refresh replaced this request
            if (reset) {
                feed.innerHTML = "";
                timelineState.lastDay = null;
            }

            if (reset && !data.items.length) {
                emptyState(feed, "Nothing here yet",
                    from || to ? "No activity in this date range." : "Documents you add and searches you make will appear here.");
                $("timelineMore").hidden = true;
                return;
            }

            data.items.forEach(entry => {
                const day = new Date(entry.at).toDateString();
                if (day !== timelineState.lastDay) {
                    timelineState.lastDay = day;
                    const heading = document.createElement("h3");
                    heading.className = "timeline-day";
                    heading.textContent = dayLabel(entry.at);
                    feed.appendChild(heading);
                }

                const item = document.createElement("div");
                item.className = `timeline-item ${entry.kind}`;
                const time = new Date(entry.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

                if (entry.kind === "document") {
                    item.innerHTML = `
                        <div class="timeline-node" aria-hidden="true">${fileIcon(entry.extension)}</div>
                        <div class="timeline-card">
                            <div class="timeline-card-header">
                                <span class="timeline-date">◷ ${escapeHtml(time)} · Added to memory</span>
                                <span class="timeline-pill type">${typeLabel(entry.extension)}</span>
                            </div>
                            <a class="timeline-card-title" target="_blank" rel="noopener" href="${previewUrl(entry.ref)}"></a>
                            <div class="timeline-card-meta">
                                <span class="timeline-pill words">${plural(entry.word_count || 0, "word")}</span>
                                <span class="timeline-pill words">${plural(entry.chunk_count || 0, "chunk")}</span>
                                ${entry.ocr_extracted ? `<span class="timeline-pill ocr">OCR</span>` : ""}
                            </div>
                        </div>`;
                } else {
                    item.innerHTML = `
                        <div class="timeline-node search" aria-hidden="true">⌕</div>
                        <div class="timeline-card">
                            <div class="timeline-card-header">
                                <span class="timeline-date">◷ ${escapeHtml(time)} · Searched</span>
                                <span class="timeline-pill words">${entry.result_count === null ? "" : plural(entry.result_count, "result")}</span>
                            </div>
                            <button type="button" class="timeline-card-title link-button"></button>
                        </div>`;
                    item.querySelector("button").addEventListener("click", () => setSearch(entry.title));
                }
                item.querySelector(".timeline-card-title").textContent = entry.title;
                feed.appendChild(item);
            });

            timelineState.offset = data.next_offset;
            $("timelineMore").hidden = !data.has_more;
        } catch (error) {
            if (isLatest()) feed.innerHTML = `<p class="panel-error">${escapeHtml(error.message)}</p>`;
        }
    }

    document.querySelectorAll(".timeline-filters .chip").forEach(chip => {
        chip.addEventListener("click", () => {
            document.querySelectorAll(".timeline-filters .chip").forEach(c => {
                c.classList.toggle("active", c === chip);
                c.setAttribute("aria-pressed", String(c === chip));
            });
            timelineState.kind = chip.dataset.kind;
            loadTimeline(true);
        });
    });
    ["timelineFrom", "timelineTo"].forEach(id => $(id).addEventListener("change", () => loadTimeline(true)));
    $("timelineMore").addEventListener("click", () => loadTimeline(false));

    // =================================================================
    // START
    // =================================================================

    function refreshAfterChange() {
        loadFiles();
        loadDashboard();
        loadTimeline(true);
        if (searchInput.value.trim()) runSearch({ save: false, page: searchState.page });
    }

    loadDashboard();
    loadFiles();
    loadHistory(true);
    loadTimeline(true);
});
