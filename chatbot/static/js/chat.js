(function () {
    "use strict";

    function getCsrfToken() {
        const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (input && input.value) return input.value;
        const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : "";
    }

    function escapeHtml(str) {
        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function linkifyEscaped(text) {
        const escaped = escapeHtml(text);
        return escaped.replace(
            /(https?:\/\/[^\s<)]+)/g,
            '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>'
        );
    }

    function formatAllExistingMessages() {
        document.querySelectorAll(".msg-row.assistant .msg-bubble[data-raw='true']").forEach(function (el) {
            el.innerHTML = linkifyEscaped(el.textContent || "");
            el.removeAttribute("data-raw");
        });
    }

    function initChat() {
        const root = document.getElementById("chat-app");
        if (!root) return;

        const apiUrl = root.dataset.apiUrl;
        const sessionInput = document.getElementById("session-id-input");
        const messagesEl = document.getElementById("chat-messages");
        const form = document.getElementById("chat-form");
        const input = document.getElementById("chat-input");
        const sendBtn = document.getElementById("chat-send-btn");
        const sessionTitleEl = document.getElementById("active-session-title");
        const welcomeBox = document.getElementById("welcome-box");

        let isSending = false;

        function scrollToBottom() {
            messagesEl.scrollTop = messagesEl.scrollHeight;
        }

        function autoResize() {
            input.style.height = "auto";
            input.style.height = Math.min(input.scrollHeight, 130) + "px";
        }

        function appendUserMessage(content, timeText) {
            if (welcomeBox) welcomeBox.remove();
            const row = document.createElement("div");
            row.className = "msg-row user";
            row.innerHTML =
                '<div class="msg-bubble">' + escapeHtml(content) + "</div>" +
                '<div class="msg-meta"><span>You</span><span>' + escapeHtml(timeText || "") + "</span></div>";
            messagesEl.appendChild(row);
            scrollToBottom();
        }

        function appendLoading() {
            const row = document.createElement("div");
            row.className = "msg-row assistant";
            row.id = "loading-bubble";
            row.innerHTML =
                '<div class="msg-bubble muted">Searching campus guide...</div>';
            messagesEl.appendChild(row);
            scrollToBottom();
        }

        function removeLoading() {
            const el = document.getElementById("loading-bubble");
            if (el) el.remove();
        }

        function appendAssistantMessage(msg, suggestions) {
            const row = document.createElement("div");
            row.className = "msg-row assistant";

            const tagClass = msg.is_matched ? "source-tag" : "source-tag unmatched";
            const confText = msg.is_matched && msg.confidence ? " (" + Math.round(msg.confidence * 100) + "% match)" : "";

            let suggestionsHtml = "";
            if (Array.isArray(suggestions) && suggestions.length > 0) {
                suggestionsHtml = '<div class="followup-wrap">';
                suggestions.forEach(function (q) {
                    suggestionsHtml +=
                        '<button type="button" class="chip" data-prompt="' + escapeHtml(q) + '">' +
                        escapeHtml(q) +
                        "</button>";
                });
                suggestionsHtml += "</div>";
            }

            row.innerHTML =
                '<div class="msg-bubble">' + linkifyEscaped(msg.content) + "</div>" +
                '<div class="msg-meta">' +
                '<span class="' + tagClass + '">Source: ' + escapeHtml(msg.source_section || "Campus Guide") + confText + "</span>" +
                "<span>" + escapeHtml(msg.created_at || "") + "</span>" +
                "</div>" +
                suggestionsHtml;

            messagesEl.appendChild(row);
            scrollToBottom();
        }

        async function sendPrompt(text) {
            const clean = (text || "").trim();
            if (!clean || isSending) return;

            isSending = true;
            sendBtn.disabled = true;
            input.value = "";
            autoResize();

            const now = new Date();
            const hhmm = now.toTimeString().slice(0, 5);
            appendUserMessage(clean, hhmm);
            appendLoading();

            try {
                const resp = await fetch(apiUrl, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": getCsrfToken(),
                    },
                    body: JSON.stringify({
                        message: clean,
                        session_id: sessionInput.value || null,
                    }),
                });
                const data = await resp.json();
                removeLoading();

                if (!resp.ok) {
                    appendAssistantMessage(
                        {
                            content: data.error || "Unable to send your message right now.",
                            source_section: "Error",
                            confidence: 0,
                            is_matched: false,
                            created_at: hhmm,
                        },
                        []
                    );
                } else {
                    if (data.session_id) {
                        sessionInput.value = data.session_id;
                        if (window.history && window.history.replaceState) {
                            window.history.replaceState(null, "", "/?session=" + data.session_id);
                        }
                    }
                    if (data.session_title && sessionTitleEl) {
                        sessionTitleEl.textContent = data.session_title;
                    }
                    appendAssistantMessage(data.assistant_message, data.suggestions);
                }
            } catch (err) {
                removeLoading();
                appendAssistantMessage(
                    {
                        content: "A connection error occurred while contacting the server. Please try again.",
                        source_section: "Network Error",
                        confidence: 0,
                        is_matched: false,
                        created_at: hhmm,
                    },
                    []
                );
            } finally {
                isSending = false;
                sendBtn.disabled = false;
                input.focus();
            }
        }

        form.addEventListener("submit", function (e) {
            e.preventDefault();
            sendPrompt(input.value);
        });

        input.addEventListener("input", autoResize);
        input.addEventListener("keydown", function (e) {
            if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendPrompt(input.value);
            }
        });

        document.addEventListener("click", function (e) {
            const btn = e.target.closest("[data-prompt]");
            if (btn) {
                e.preventDefault();
                sendPrompt(btn.getAttribute("data-prompt"));
            }
        });

        formatAllExistingMessages();
        scrollToBottom();

        // Support ?ask=... from the Courses page.
        const urlParams = new URLSearchParams(window.location.search);
        const autoAsk = urlParams.get("ask");
        if (autoAsk) {
            urlParams.delete("ask");
            const qs = urlParams.toString();
            const cleanUrl = window.location.pathname + (qs ? "?" + qs : "");
            if (window.history && window.history.replaceState) {
                window.history.replaceState(null, "", cleanUrl);
            }
            sendPrompt(autoAsk);
        }
    }

    function initKnowledgeEditorStats() {
        const editor = document.getElementById("knowledge-editor");
        const statsEl = document.getElementById("live-editor-stats");
        if (!editor || !statsEl) return;

        function update() {
            const val = editor.value || "";
            const chars = val.length;
            const lines = val ? val.split(/\r\n|\r|\n/).length : 0;
            statsEl.textContent = lines + " lines, " + chars.toLocaleString() + " characters";
        }
        editor.addEventListener("input", update);
        update();
    }

    document.addEventListener("DOMContentLoaded", function () {
        initChat();
        initKnowledgeEditorStats();
    });
})();
