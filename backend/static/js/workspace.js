document.addEventListener("DOMContentLoaded", () => {

    // =====================================
    // ELEMENT REFERENCES
    // =====================================

    const fileInput = document.getElementById("fileInput");
    const uploadTrigger = document.getElementById("uploadTrigger");
    const browseFiles = document.getElementById("browseFiles");
    const emptyUploadTrigger = document.getElementById("emptyUploadTrigger");

    const uploadArea = document.getElementById("uploadArea");
    const uploadStatus = document.getElementById("uploadStatus");
    const filesLoading = document.getElementById("filesLoading");
    const filesList = document.getElementById("filesList");
    const fileCount = document.getElementById("fileCount");

    const memorySearch = document.getElementById("memorySearch");
    const searchButton = document.getElementById("searchButton");

    const viewAllFiles = document.getElementById("viewAllFiles");
    const filesHeading = document.getElementById("filesHeading");

    const searchResults = document.getElementById("searchResults");
    const searchResultsList = document.getElementById("searchResultsList");
    const searchResultCount = document.getElementById("searchResultCount");
    const searchLoading = document.getElementById("searchLoading");

    // Search History
    const searchHistoryList = document.getElementById("searchHistoryList");
    const clearSearchHistoryButton = document.getElementById("clearSearchHistory");

    const timelineFeed = document.getElementById("timelineFeed");
    const timelineStats = document.getElementById("timelineStats");
    const timelineEmptyState = document.getElementById("timelineEmptyState");

    const navOverview = document.getElementById("navOverview");
    const navMemories = document.getElementById("navMemories");
    const navTimeline = document.getElementById("navTimeline");


    // =====================================
    // APPLICATION STATE
    // =====================================

    let uploadedFiles = [];
    let activeFilter = "all";
    let searchDebounceTimer = null;


    // =====================================
    // UTILITY HELPERS
    // =====================================

    function escapeHtml(str) {
        if (!str) return "";

        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }


    function highlightHtml(text, terms) {
        if (!text) return "";

        let escaped = escapeHtml(text);

        if (!terms || !terms.length) return escaped;

        terms.forEach(term => {

            if (!term || term.length < 2) return;

            const regex = new RegExp(
                `(${term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`,
                "gi"
            );

            escaped = escaped.replace(regex, "<mark>$1</mark>");
        });

        return escaped;
    }


    function getFileType(filename) {

        const ext = (filename || "")
            .split(".")
            .pop()
            .toLowerCase();

        if (["png", "jpg", "jpeg"].includes(ext)) {
            return "image";
        }

        if (["pdf", "docx", "txt", "md"].includes(ext)) {
            return "document";
        }

        return "other";
    }


    function getFileIcon(filename) {

        const ext = (filename || "")
            .split(".")
            .pop()
            .toLowerCase();

        if (ext === "pdf") return "📄";

        if (ext === "docx" || ext === "doc") return "📃";

        return "▫";
    }


    function formatSize(bytes) {

        if (!bytes || bytes <= 0) return "0 B";

        if (bytes < 1024) return `${bytes} B`;

        if (bytes < 1024 * 1024) {
            return `${(bytes / 1024).toFixed(1)} KB`;
        }

        return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    }


    function formatTimelineDate(isoStr) {

        if (!isoStr) return "Captured Recently";

        try {

            const d = new Date(isoStr);

            if (isNaN(d.getTime())) {
                return "Captured Recently";
            }

            const now = new Date();
            const diffMs = now - d;
            const diffMins = Math.floor(diffMs / 60000);
            const diffHours = Math.floor(diffMins / 60);
            const diffDays = Math.floor(diffHours / 24);

            const timeStr = d.toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit"
            });

            if (diffMins < 60) {
                return diffMins <= 1
                    ? `Just now · ${timeStr}`
                    : `${diffMins} mins ago · ${timeStr}`;
            }

            if (diffDays === 0) {
                return `Today · ${timeStr}`;
            }

            if (diffDays === 1) {
                return `Yesterday · ${timeStr}`;
            }

            return (
                d.toLocaleDateString([], {
                    month: "short",
                    day: "numeric",
                    year: "numeric"
                }) + ` · ${timeStr}`
            );

        } catch {
            return "Captured Recently";
        }
    }


    // =====================================
    // FILE PICKER
    // =====================================

    function openFilePicker() {

        if (fileInput) {
            fileInput.click();
        }
    }


    [uploadTrigger, browseFiles, emptyUploadTrigger].forEach(button => {

        if (button) {
            button.addEventListener("click", openFilePicker);
        }
    });


    // =====================================
    // FILE UPLOAD & INDEXING
    // =====================================

    async function uploadFiles(files) {

        if (!files || !files.length) return;

        const formData = new FormData();

        Array.from(files).forEach(file => {
            formData.append("files", file);
        });

        if (uploadStatus) {

            uploadStatus.textContent =
                "Processing documents, extracting text & indexing...";

            uploadStatus.style.color = "var(--workspace-purple)";
        }

        try {

            const response = await fetch("/upload", {
                method: "POST",
                body: formData
            });

            const result = await response.json();

            if (!response.ok && response.status !== 207) {
                throw new Error(result.error || "Upload failed.");
            }

            const errors = result.errors || [];
            const processedFiles = result.files || [];

            let statusMessage = result.message || "Upload completed.";

            const duplicates = processedFiles.filter(
                file => file.redundancy_prevented || file.note
            );

            if (duplicates.length) {

                const duplicateNames = duplicates
                    .map(file => file.name)
                    .join(", ");

                statusMessage =
                    `Redundancy prevented: ${duplicateNames} is already indexed in your memory.`;

            } else if (errors.length) {

                statusMessage += " (" + errors.join(" | ") + ")";
            }

            if (uploadStatus) {

                uploadStatus.textContent = statusMessage;

                uploadStatus.style.color =
                    errors.length && !processedFiles.length
                        ? "#ef4444"
                        : "#10b981";
            }

            await loadFiles();

            // Refresh active search without creating another history entry.
            const currentQuery = memorySearch
                ? memorySearch.value.trim()
                : "";

            if (currentQuery) {
                performSearch(currentQuery, false);
            }

        } catch (error) {

            console.error("Upload error:", error);

            if (uploadStatus) {
                uploadStatus.textContent = error.message;
                uploadStatus.style.color = "#f87171";
            }

        } finally {

            if (fileInput) {
                fileInput.value = "";
            }
        }
    }


    if (fileInput) {

        fileInput.addEventListener("change", event => {
            uploadFiles(event.target.files);
        });
    }


    // =====================================
    // DRAG AND DROP
    // =====================================

    if (uploadArea) {

        ["dragenter", "dragover"].forEach(eventName => {

            uploadArea.addEventListener(eventName, event => {

                event.preventDefault();

                uploadArea.classList.add("drag-over");
            });
        });


        ["dragleave", "drop"].forEach(eventName => {

            uploadArea.addEventListener(eventName, event => {

                event.preventDefault();

                uploadArea.classList.remove("drag-over");
            });
        });


        uploadArea.addEventListener("drop", event => {

            uploadFiles(event.dataTransfer.files);
        });
    }


    // =====================================
    // NATURAL LANGUAGE SEARCH
    // =====================================

    async function performSearch(query, saveHistory = false) {

        const cleanQuery = (query || "").trim();

        if (!cleanQuery) {

            if (searchResults) {
                searchResults.hidden = true;
            }

            return;
        }

        if (searchResults) {
            searchResults.hidden = false;
        }

        if (searchLoading) {
            searchLoading.style.display = "block";
        }

        if (searchResultCount) {
            searchResultCount.textContent = "Searching files...";
        }

        if (searchResultsList) {
            searchResultsList.innerHTML = "";
        }

        try {

            const searchUrl =
                `/search?q=${encodeURIComponent(cleanQuery)}` +
                `&save_history=${saveHistory}`;

            const response = await fetch(searchUrl);

            if (!response.ok) {
                throw new Error("Search service unavailable.");
            }

            const data = await response.json();

            const results = data.results || [];

            if (searchResultCount) {

                searchResultCount.textContent =
                    `${results.length} ${
                        results.length === 1
                            ? "match found"
                            : "matches found"
                    }`;
            }

            if (!searchResultsList) return;

            searchResultsList.innerHTML = "";

            if (!results.length) {

                searchResultsList.innerHTML = `
                    <div class="search-no-results">
                        No matching files found for "${escapeHtml(cleanQuery)}".<br>

                        <small style="color:var(--workspace-muted);margin-top:6px;display:inline-block;">
                            Try describing key subjects, document contents, or upload relevant files.
                        </small>
                    </div>
                `;

            } else {

                results.forEach(res => {

                    const item = document.createElement("div");
                    item.className = "search-result-item";

                    const thumbnail = document.createElement("div");
                    thumbnail.className = "search-result-thumbnail";

                    const type = getFileType(res.document_name);

                    if (type === "image") {

                        const img = document.createElement("img");

                        img.src =
                            `/preview/${encodeURIComponent(res.stored_name)}`;

                        img.alt = res.document_name;

                        thumbnail.appendChild(img);

                    } else {

                        thumbnail.textContent =
                            getFileIcon(res.document_name);
                    }


                    const info = document.createElement("div");
                    info.className = "search-result-info";


                    // Header

                    const header = document.createElement("div");
                    header.className = "search-result-header";

                    const name = document.createElement("strong");
                    name.textContent = res.document_name;

                    const scoreBadge = document.createElement("span");

                    const searchType = res.search_type || "semantic";

                    scoreBadge.className =
                        `search-badge ${searchType}`;

                    scoreBadge.innerHTML = `
                        <span class="search-result-score">
                            ${res.relevance_score}%
                        </span>

                        <span>
                            ${searchType.toUpperCase()}
                        </span>
                    `;

                    header.append(name, scoreBadge);


                    // File details

                    const details = document.createElement("small");

                    details.textContent =
                        `${(res.file_type || type).toUpperCase()} · ${formatSize(res.size || 0)}`;


                    // Matching content

                    const snippet = document.createElement("div");

                    snippet.className = "search-result-snippet";

                    snippet.innerHTML = highlightHtml(
                        res.matching_content,
                        res.matched_terms
                    );


                    // Explanation

                    const explanation = document.createElement("div");

                    explanation.className =
                        "search-result-explanation";

                    explanation.innerHTML = `
                        <span class="explanation-icon">💡</span>

                        <span>
                            <strong>Why this matched:</strong>
                            ${escapeHtml(res.reason)}
                        </span>
                    `;


                    info.append(
                        header,
                        details,
                        snippet,
                        explanation
                    );


                    // Preview button

                    const previewButton = document.createElement("button");

                    previewButton.className =
                        "search-result-preview";

                    previewButton.textContent = "Preview File";

                    previewButton.addEventListener("click", () => {

                        window.open(
                            `/preview/${encodeURIComponent(res.stored_name)}`,
                            "_blank",
                            "noopener"
                        );
                    });


                    item.append(
                        thumbnail,
                        info,
                        previewButton
                    );

                    searchResultsList.appendChild(item);
                });
            }


            // Refresh Search History after explicit searches.

            if (saveHistory) {
                await loadSearchHistory();
            }

        } catch (error) {

            console.error("Search error:", error);

            if (searchResultsList) {

                searchResultsList.innerHTML = `
                    <div class="search-no-results" style="color:#f87171;">
                        Search request error: ${escapeHtml(error.message)}
                    </div>
                `;
            }

        } finally {

            if (searchLoading) {
                searchLoading.style.display = "none";
            }
        }
    }


    // =====================================
    // SEARCH HISTORY
    // =====================================

    async function loadSearchHistory() {

        if (!searchHistoryList) return;

        try {

            const response = await fetch("/search-history");

            if (!response.ok) {
                throw new Error("Could not load search history.");
            }

            const data = await response.json();

            const history = data.history || [];

            searchHistoryList.innerHTML = "";

            if (!history.length) {

                searchHistoryList.innerHTML = `
                    <div class="search-history-empty">
                        No search history yet. Your searches will appear here.
                    </div>
                `;

                return;
            }


            history.forEach(item => {

                const historyItem = document.createElement("div");

                historyItem.className = "search-history-item";


                // Previous search query

                const queryButton = document.createElement("button");

                queryButton.className = "search-history-query";

                queryButton.textContent = item.query;

                queryButton.addEventListener("click", () => {

                    if (memorySearch) {
                        memorySearch.value = item.query;
                    }

                    // Re-run without saving a duplicate history entry.

                    performSearch(item.query, false);
                });


                // Search date

                const date = document.createElement("small");

                date.className = "search-history-date";

                if (item.searched_at) {

                    const parsedDate = new Date(item.searched_at);

                    date.textContent = isNaN(parsedDate.getTime())
                        ? ""
                        : parsedDate.toLocaleString();
                }


                historyItem.append(
                    queryButton,
                    date
                );

                searchHistoryList.appendChild(historyItem);
            });

        } catch (error) {

            console.error("Search history error:", error);

            searchHistoryList.innerHTML = `
                <div class="search-history-empty">
                    Could not load search history.
                </div>
            `;
        }
    }


    // =====================================
    // CLEAR SEARCH HISTORY
    // =====================================

    if (clearSearchHistoryButton) {

        clearSearchHistoryButton.addEventListener("click", async () => {

            const confirmed = confirm(
                "Are you sure you want to clear your entire search history?"
            );

            if (!confirmed) return;

            try {

                const response = await fetch("/search-history", {
                    method: "DELETE"
                });

                const result = await response.json();

                if (!response.ok) {

                    throw new Error(
                        result.error || "Could not clear search history."
                    );
                }

                await loadSearchHistory();

            } catch (error) {

                console.error("Clear history error:", error);

                alert(error.message);
            }
        });
    }


    // =====================================
    // MEMORY LIBRARY RENDERING
    // =====================================

    function getFilteredFiles() {

        let files = [...uploadedFiles];

        if (activeFilter === "image") {

            files = files.filter(
                file => getFileType(file.name) === "image"
            );

        } else if (activeFilter === "document") {

            files = files.filter(
                file => getFileType(file.name) === "document"
            );

        } else if (activeFilter === "recent") {

            files.sort((a, b) =>
                (b.upload_time || "").localeCompare(
                    a.upload_time || ""
                )
            );

            files = files.slice(0, 8);
        }

        return files;
    }


    function renderFiles() {

        const filteredFiles = getFilteredFiles();

        if (fileCount) {

            fileCount.textContent =
                `${uploadedFiles.length} ${
                    uploadedFiles.length === 1
                        ? "file"
                        : "files"
                }`;
        }

        if (!filesList) return;

        filesList.innerHTML = "";

        if (!filteredFiles.length) {

            let emptyTitle = "No files in this section";

            let emptyMsg =
                "Upload documents or images to search inside them.";

            if (activeFilter === "image") {

                emptyTitle = "No photos or screenshots found";

                emptyMsg =
                    "Upload PNG or JPG images with visible text to search them with OCR.";

            } else if (activeFilter === "document") {

                emptyTitle = "No documents found";

                emptyMsg =
                    "Upload a PDF, DOCX or TXT file to search and retrieve by content.";

            } else if (activeFilter === "recent") {

                emptyTitle = "No recent files";

                emptyMsg =
                    "Upload files to see your latest uploads here.";
            }

            filesList.innerHTML = `
                <div class="empty-state">

                    <div class="empty-icon">✧</div>

                    <h3>${escapeHtml(emptyTitle)}</h3>

                    <p>${escapeHtml(emptyMsg)}</p>

                </div>
            `;

            return;
        }


        filteredFiles.forEach(file => {

            const type = getFileType(file.name);

            const icon = getFileIcon(file.name);

            const row = document.createElement("div");

            row.className = "file-row";


            // File icon or thumbnail

            const iconBox = document.createElement("div");

            iconBox.className = "file-type-icon";

            if (type === "image") {

                const imgThumb = document.createElement("img");

                imgThumb.src =
                    `/preview/${encodeURIComponent(file.stored_name)}`;

                imgThumb.alt = file.name;

                imgThumb.style.width = "100%";
                imgThumb.style.height = "100%";
                imgThumb.style.objectFit = "cover";
                imgThumb.style.borderRadius = "8px";

                imgThumb.onerror = () => {

                    iconBox.textContent = "🖼️";
                };

                iconBox.appendChild(imgThumb);

            } else {

                iconBox.textContent = icon;
            }


            // File information

            const info = document.createElement("div");

            info.className = "file-row-info";

            const name = document.createElement("strong");

            name.textContent = file.name;

            const details = document.createElement("small");

            let wordMeta = "";

            if (type === "image") {

                wordMeta = file.word_count
                    ? ` · ${file.word_count} words (OCR indexed)`
                    : " · Image (OCR indexed)";

            } else if (file.word_count) {

                wordMeta = ` · ${file.word_count} words`;
            }

            const privacyMeta = file.privacy_protected
                ? " · 🔒 Privacy Processed"
                : "";

            details.textContent =
                `${(file.extension || type).toUpperCase()} · ${formatSize(file.size || 0)}${wordMeta}${privacyMeta}`;

            info.append(name, details);


            // File actions

            const actions = document.createElement("div");

            actions.className = "file-actions";

            const previewButton = document.createElement("button");

            previewButton.className = "file-action-button";

            previewButton.textContent = "Preview";

            previewButton.addEventListener("click", () => {

                window.open(
                    `/preview/${encodeURIComponent(file.stored_name)}`,
                    "_blank",
                    "noopener"
                );
            });


            const deleteButton = document.createElement("button");

            deleteButton.className =
                "file-action-button delete-action";

            deleteButton.textContent = "Delete";

            deleteButton.addEventListener("click", () => {

                deleteFile(file);
            });


            actions.append(
                previewButton,
                deleteButton
            );

            row.append(
                iconBox,
                info,
                actions
            );

            filesList.appendChild(row);
        });
    }


    // =====================================
    // LOAD FILES FROM FLASK
    // =====================================

    async function loadFiles() {

        if (filesLoading) {
            filesLoading.style.display = "block";
        }

        if (filesList) {
            filesList.style.display = "none";
        }

        try {

            const response = await fetch("/files");

            if (!response.ok) {
                throw new Error("Could not load your uploaded files.");
            }

            const result = await response.json();

            uploadedFiles = result.files || [];

            renderFiles();

            renderTimeline(uploadedFiles);

        } catch (error) {

            console.error("File loading error:", error);

            if (uploadStatus) {
                uploadStatus.textContent = error.message;
            }

        } finally {

            if (filesLoading) {
                filesLoading.style.display = "none";
            }

            if (filesList) {
                filesList.style.display = "";
            }
        }
    }


    // =====================================
    // DELETE FILE
    // =====================================

    async function deleteFile(file) {

        const confirmed = confirm(
            `Are you sure you want to delete "${file.name}" from RecallQ?`
        );

        if (!confirmed) return;

        try {

            const response = await fetch(
                `/delete/${encodeURIComponent(file.stored_name)}`,
                {
                    method: "DELETE"
                }
            );

            const result = await response.json();

            if (!response.ok) {

                throw new Error(
                    result.error || "Could not delete file."
                );
            }

            if (uploadStatus) {

                uploadStatus.textContent = result.message;

                uploadStatus.style.color = "#34d399";
            }

            await loadFiles();

            // Refresh active search without creating a history entry.

            const currentQuery = memorySearch
                ? memorySearch.value.trim()
                : "";

            if (currentQuery) {
                performSearch(currentQuery, false);
            }

        } catch (error) {

            console.error("Delete error:", error);

            if (uploadStatus) {

                uploadStatus.textContent = error.message;

                uploadStatus.style.color = "#f87171";
            }
        }
    }


    // =====================================
    // SEARCH EVENT LISTENERS
    // =====================================

    // Explicit search using button.

    if (searchButton && memorySearch) {

        searchButton.addEventListener("click", () => {

            clearTimeout(searchDebounceTimer);

            performSearch(memorySearch.value, true);
        });
    }


    // Live search while typing.

    if (memorySearch) {

        memorySearch.addEventListener("input", () => {

            clearTimeout(searchDebounceTimer);

            const query = memorySearch.value.trim();

            if (!query) {

                if (searchResults) {
                    searchResults.hidden = true;
                }

                return;
            }

            // Automatic search does not save history.

            searchDebounceTimer = setTimeout(() => {

                performSearch(query, false);

            }, 300);
        });


        // Explicit search using Enter.

        memorySearch.addEventListener("keydown", event => {

            if (event.key === "Enter") {

                event.preventDefault();

                clearTimeout(searchDebounceTimer);

                performSearch(memorySearch.value, true);
            }
        });
    }


    // Quick search suggestions.

    document.querySelectorAll(".suggestion").forEach(button => {

        button.addEventListener("click", () => {

            const term = button.textContent.trim();

            if (memorySearch) {
                memorySearch.value = term;
            }

            performSearch(term, true);
        });
    });


    // =====================================
    // MEMORY TIMELINE RENDERING
    // =====================================

    function renderTimeline(files) {

        if (!timelineFeed) return;

        const timelineFiles = [...(files || [])].sort((a, b) => {

            const timeA = a.upload_time
                ? new Date(a.upload_time).getTime()
                : 0;

            const timeB = b.upload_time
                ? new Date(b.upload_time).getTime()
                : 0;

            return timeB - timeA;
        });


        if (timelineStats) {

            timelineStats.textContent =
                `${timelineFiles.length} ${
                    timelineFiles.length === 1
                        ? "file indexed"
                        : "files indexed"
                }`;
        }

        timelineFeed.innerHTML = "";

        if (!timelineFiles.length) {

            if (timelineEmptyState) {
                timelineEmptyState.style.display = "flex";
            }

            return;
        }

        if (timelineEmptyState) {
            timelineEmptyState.style.display = "none";
        }


        timelineFiles.forEach(file => {

            const type = getFileType(file.name);

            const icon = getFileIcon(file.name);

            const dateStr = formatTimelineDate(file.upload_time);

            const item = document.createElement("div");

            item.className = "timeline-item";


            // Timeline node

            const node = document.createElement("div");

            node.className = "timeline-node";

            if (type === "image") {

                const img = document.createElement("img");

                img.src =
                    `/preview/${encodeURIComponent(file.stored_name)}`;

                img.alt = file.name;

                img.onerror = () => {

                    node.textContent = "🖼️";
                };

                node.appendChild(img);

            } else {

                node.textContent = icon;
            }


            // Timeline card

            const card = document.createElement("div");

            card.className = "timeline-card";


            // Header

            const header = document.createElement("div");

            header.className = "timeline-card-header";

            const dateLabel = document.createElement("span");

            dateLabel.className = "timeline-date";

            dateLabel.textContent = `◷ ${dateStr}`;

            const typeBadge = document.createElement("span");

            typeBadge.className = "timeline-pill type";

            typeBadge.textContent =
                (file.extension || type)
                    .replace(".", "")
                    .toUpperCase();

            header.append(
                dateLabel,
                typeBadge
            );


            // Title

            const title = document.createElement("h4");

            title.className = "timeline-card-title";

            title.textContent = file.name;


            // Metadata

            const meta = document.createElement("div");

            meta.className = "timeline-card-meta";

            const sizePill = document.createElement("span");

            sizePill.className = "timeline-pill words";

            sizePill.textContent = formatSize(file.size || 0);

            const wordPill = document.createElement("span");
            wordPill.className = "timeline-pill words";

            wordPill.textContent = file.word_count
                ? `${file.word_count} words`
                : "OCR indexed";

            meta.append(
                sizePill,
                wordPill
            );


            // Card assembly

            card.append(
                header,
                title,
                meta
            );

            item.append(
                node,
                card
            );

            timelineFeed.appendChild(item);
        });
    }
});
