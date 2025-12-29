// ==UserScript==
// @name         Mysterious POC Runner
// @namespace    local
// @version      0.1
// @description  Run refresh and admin requests with a button
// @match        *://*/*
// @grant        GM_xmlhttpRequest
// @connect      *
// @run-at       document-end
// ==/UserScript==

(function () {
  "use strict";

  function randomHex(bytesLen) {
    var bytes = new Uint8Array(bytesLen);
    crypto.getRandomValues(bytes);
    var out = "";
    for (var i = 0; i < bytes.length; i += 1) {
      out += bytes[i].toString(16).padStart(2, "0");
    }
    return out;
  }

  function normalizeBaseUrl(raw) {
    return raw.replace(/\/+$/, "");
  }

  function gmRequest(opts) {
    return new Promise(function (resolve, reject) {
      GM_xmlhttpRequest({
        method: opts.method,
        url: opts.url,
        headers: opts.headers || {},
        data: opts.data || null,
        onload: function (resp) {
          resolve(resp);
        },
        onerror: function (err) {
          reject(err);
        },
        ontimeout: function () {
          reject(new Error("Request timed out"));
        }
      });
    });
  }

  function createUI() {
    var panel = document.createElement("div");
    panel.style.position = "fixed";
    panel.style.right = "16px";
    panel.style.bottom = "16px";
    panel.style.width = "320px";
    panel.style.zIndex = "99999";
    panel.style.background = "#111827";
    panel.style.color = "#f9fafb";
    panel.style.border = "1px solid #1f2937";
    panel.style.borderRadius = "10px";
    panel.style.boxShadow = "0 8px 24px rgba(0, 0, 0, 0.25)";
    panel.style.font = "14px/1.4 ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, \"Liberation Mono\", \"Courier New\", monospace";
    panel.style.padding = "12px";

    var title = document.createElement("div");
    title.textContent = "Mysterious POC";
    title.style.fontWeight = "600";
    title.style.marginBottom = "8px";
    panel.appendChild(title);

    var baseLabel = document.createElement("label");
    baseLabel.textContent = "BASE_URL";
    baseLabel.style.display = "block";
    baseLabel.style.marginBottom = "4px";
    panel.appendChild(baseLabel);

    var baseInput = document.createElement("input");
    baseInput.type = "text";
    baseInput.value = window.location.origin;
    baseInput.placeholder = "http://127.0.0.1:3000";
    baseInput.style.width = "100%";
    baseInput.style.boxSizing = "border-box";
    baseInput.style.marginBottom = "8px";
    baseInput.style.padding = "6px 8px";
    baseInput.style.borderRadius = "6px";
    baseInput.style.border = "1px solid #374151";
    baseInput.style.background = "#0b1220";
    baseInput.style.color = "#f9fafb";
    panel.appendChild(baseInput);

    var tokenLabel = document.createElement("label");
    tokenLabel.textContent = "TOKEN";
    tokenLabel.style.display = "block";
    tokenLabel.style.marginBottom = "4px";
    panel.appendChild(tokenLabel);

    var tokenInput = document.createElement("input");
    tokenInput.type = "text";
    tokenInput.value = randomHex(16);
    tokenInput.placeholder = "32 hex chars";
    tokenInput.style.width = "100%";
    tokenInput.style.boxSizing = "border-box";
    tokenInput.style.marginBottom = "8px";
    tokenInput.style.padding = "6px 8px";
    tokenInput.style.borderRadius = "6px";
    tokenInput.style.border = "1px solid #374151";
    tokenInput.style.background = "#0b1220";
    tokenInput.style.color = "#f9fafb";
    panel.appendChild(tokenInput);

    var buttonRow = document.createElement("div");
    buttonRow.style.display = "flex";
    buttonRow.style.gap = "8px";
    buttonRow.style.marginBottom = "8px";
    panel.appendChild(buttonRow);

    var runButton = document.createElement("button");
    runButton.textContent = "Run";
    runButton.style.flex = "1";
    runButton.style.padding = "8px";
    runButton.style.borderRadius = "6px";
    runButton.style.border = "1px solid #2563eb";
    runButton.style.background = "#1d4ed8";
    runButton.style.color = "#f9fafb";
    runButton.style.cursor = "pointer";
    buttonRow.appendChild(runButton);

    var newTokenButton = document.createElement("button");
    newTokenButton.textContent = "New Token";
    newTokenButton.style.flex = "1";
    newTokenButton.style.padding = "8px";
    newTokenButton.style.borderRadius = "6px";
    newTokenButton.style.border = "1px solid #374151";
    newTokenButton.style.background = "#111827";
    newTokenButton.style.color = "#f9fafb";
    newTokenButton.style.cursor = "pointer";
    buttonRow.appendChild(newTokenButton);

    var output = document.createElement("pre");
    output.style.margin = "0";
    output.style.padding = "8px";
    output.style.background = "#0b1220";
    output.style.borderRadius = "6px";
    output.style.border = "1px solid #374151";
    output.style.maxHeight = "200px";
    output.style.overflow = "auto";
    output.textContent = "Ready.";
    panel.appendChild(output);

    function log(text) {
      output.textContent = text;
    }

    function append(text) {
      output.textContent += "\n" + text;
      output.scrollTop = output.scrollHeight;
    }

    newTokenButton.addEventListener("click", function () {
      tokenInput.value = randomHex(16);
    });

    runButton.addEventListener("click", function () {
      var baseUrl = baseInput.value.trim();
      if (!baseUrl) {
        log("Missing BASE_URL.");
        return;
      }

      var token = tokenInput.value.trim();
      if (!token) {
        token = randomHex(16);
        tokenInput.value = token;
      }

      baseUrl = normalizeBaseUrl(baseUrl);
      log("BASE_URL=" + baseUrl + "\nTOKEN=" + token);

      try {
        window.localStorage.setItem("authToken", token);
        append("Saved authToken to localStorage.");
      } catch (err) {
        append(
          "Failed to save authToken to localStorage: " +
            (err && err.message ? err.message : String(err))
        );
      }

      var authHeader = {
        Authorization: "Bearer " + token
      };

      gmRequest({
        method: "POST",
        url: baseUrl + "/web/auth/refresh",
        headers: authHeader
      })
        .then(function (resp) {
          append("\n== refresh ==");
          append(resp.status + " " + resp.statusText);
          if (resp.responseHeaders) {
            append(resp.responseHeaders.trim());
          }
          if (resp.responseText) {
            append(resp.responseText.trim());
          }
          return gmRequest({
            method: "GET",
            url: baseUrl + "/admin/claude-relay-config",
            headers: authHeader
          });
        })
        .then(function (resp) {
          append("\n== admin ==");
          append(resp.status + " " + resp.statusText);
          if (resp.responseHeaders) {
            append(resp.responseHeaders.trim());
          }
          if (resp.responseText) {
            append(resp.responseText.trim());
          }
        })
        .catch(function (err) {
          append("\nRequest failed: " + (err && err.message ? err.message : String(err)));
        });
    });

    document.body.appendChild(panel);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", createUI);
  } else {
    createUI();
  }
})();
