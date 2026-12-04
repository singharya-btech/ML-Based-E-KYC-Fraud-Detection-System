"""Lightweight HTML5 UI for Digio's hosted E-KYC verification workflow."""

_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Identity Verification</title>
  <style>
    :root { color-scheme: light; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
    body { margin: 0; background: #f0f2f6; color: #1f2937; }
    main { max-width: 680px; margin: 40px auto; padding: 28px; background: #ffffff; border-radius: 12px; box-shadow: 0 2px 12px rgba(15, 23, 42, 0.08); }
    h1 { margin: 0 0 6px; font-size: 1.75rem; }
    .caption { margin: 0 0 24px; color: #4b5563; font-size: 0.95rem; }
    label { display: block; font-weight: 600; margin: 16px 0 6px; font-size: 0.92rem; }
    select, input[type="text"] { width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1px solid #d1d5db; border-radius: 8px; font-size: 1rem; background: #fff; }
    .consent { display: flex; gap: 10px; align-items: flex-start; margin: 18px 0; font-weight: 400; font-size: 0.92rem; line-height: 1.45; }
    .consent input { margin-top: 3px; flex-shrink: 0; }
    .actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; }
    button { cursor: pointer; border: 1px solid #d1d5db; border-radius: 8px; padding: 10px 16px; font-size: 0.95rem; font-weight: 600; background: #fff; color: #111827; }
    button.primary { background: #ff4b4b; border-color: #ff4b4b; color: #fff; }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    .alert { margin-top: 16px; padding: 12px 14px; border-radius: 8px; font-size: 0.92rem; line-height: 1.4; }
    .alert.success { background: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; }
    .alert.error { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }
    .alert.info { background: #eff6ff; color: #1e40af; border: 1px solid #bfdbfe; }
    .hidden { display: none; }
    .panel { margin-top: 22px; padding-top: 18px; border-top: 1px solid #e5e7eb; }
    .hint { color: #4b5563; font-size: 0.9rem; margin: 8px 0 12px; }
  </style>
</head>
<body>
  <main>
    <h1>Identity Verification</h1>
    <p class="caption">Verification is completed in Digio's hosted KYC flow.</p>

    <form id="kyc-form" novalidate>
      <label for="document-type">Document type</label>
      <select id="document-type" name="document_type">
        <option value="PAN">PAN</option>
        <option value="AADHAAR">AADHAAR</option>
      </select>

      <label for="customer-identifier">Email or mobile number</label>
      <input id="customer-identifier" name="customer_identifier" type="text" autocomplete="off" placeholder="name@example.com or +919876543210">

      <label class="consent">
        <input id="consent" name="consent" type="checkbox">
        <span>I consent to Digio processing my identity document and selfie for this KYC request. The website will receive the verification status, not retain my uploaded images.</span>
      </label>

      <div class="actions">
        <button id="start-btn" class="primary" type="submit" disabled>Start secure verification</button>
      </div>
    </form>

    <div id="form-feedback" class="alert hidden" role="status" aria-live="polite"></div>

    <section id="session-panel" class="panel hidden" aria-live="polite">
      <div class="alert success">Verification request created. Continue in Digio's secure flow below.</div>
      <p id="digio-message" class="hint" role="status" aria-live="polite">Your documents and live face capture are handled in Digio's verification flow.</p>
      <div class="actions">
        <button id="digio-launch-btn" type="button">Continue securely with Digio</button>
        <button id="refresh-btn" type="button">Refresh verification status</button>
        <button id="reset-btn" type="button">Start a different verification</button>
      </div>
      <div id="status-feedback" class="alert hidden" role="status" aria-live="polite"></div>
    </section>
  </main>

  <script nonce="__CSP_NONCE__">
    const form = document.getElementById("kyc-form");
    const docTypeEl = document.getElementById("document-type");
    const identifierEl = document.getElementById("customer-identifier");
    const consentEl = document.getElementById("consent");
    const startBtn = document.getElementById("start-btn");
    const formFeedback = document.getElementById("form-feedback");
    const sessionPanel = document.getElementById("session-panel");
    const digioMessage = document.getElementById("digio-message");
    const digioLaunchBtn = document.getElementById("digio-launch-btn");
    const refreshBtn = document.getElementById("refresh-btn");
    const resetBtn = document.getElementById("reset-btn");
    const statusFeedback = document.getElementById("status-feedback");

    let activeSession = null;
    const loadedSdkUrls = new Set();

    function setAlert(el, kind, text) {
      el.className = kind ? `alert ${kind}` : "alert hidden";
      el.textContent = text || "";
    }

    function syncStartButton() {
      startBtn.disabled = !identifierEl.value.trim() || !consentEl.checked;
    }

    function loadDigioSdk(environment) {
      const base = environment === "production" ? "https://app.digio.in" : "https://ext.digio.in";
      const src = `${base}/sdk/v11/digio.js`;
      if (typeof window.Digio === "function" && loadedSdkUrls.has(src)) {
        return Promise.resolve();
      }
      return new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = src;
        script.onload = () => {
          loadedSdkUrls.add(src);
          resolve();
        };
        script.onerror = () => reject(new Error("Digio could not be loaded."));
        document.head.appendChild(script);
      });
    }

    identifierEl.addEventListener("input", syncStartButton);
    consentEl.addEventListener("change", syncStartButton);

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      setAlert(formFeedback, "", "");
      startBtn.disabled = true;
      try {
        const response = await fetch("/api/sessions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            customer_identifier: identifierEl.value.trim(),
            document_type: docTypeEl.value,
            consent: consentEl.checked,
          }),
        });
        const data = await response.json();
        if (!response.ok) {
          setAlert(formFeedback, "error", data.detail || "Could not start Digio KYC session.");
          return;
        }
        activeSession = data;
        setAlert(statusFeedback, "", "");
        digioMessage.textContent = "Your documents and live face capture are handled in Digio's verification flow.";
        sessionPanel.classList.remove("hidden");
      } catch (_err) {
        setAlert(formFeedback, "error", "Could not reach the KYC gateway.");
      } finally {
        syncStartButton();
      }
    });

    digioLaunchBtn.addEventListener("click", async () => {
      if (!activeSession) return;
      digioLaunchBtn.disabled = true;
      try {
        await loadDigioSdk(activeSession.environment);
        if (typeof window.Digio !== "function") {
          digioMessage.textContent = "Digio could not be loaded. Check your connection and retry.";
          digioLaunchBtn.disabled = false;
          return;
        }
        const digio = new window.Digio({
          environment: activeSession.environment,
          is_iframe: true,
          callback: (response) => {
            digioLaunchBtn.disabled = false;
            digioMessage.textContent = response && response.error_code
              ? "The Digio flow ended without completion. You can retry or check status below."
              : "Digio returned control. Check the provider status below; this message is not a verification result.";
          },
        });
        digio.init();
        if (activeSession.access_token_id) {
          digio.submit(activeSession.request_id, activeSession.customer_identifier, activeSession.access_token_id);
        } else {
          digio.submit(activeSession.request_id, activeSession.customer_identifier);
        }
      } catch (_err) {
        digioMessage.textContent = "Digio could not be loaded. Check your connection and retry.";
        digioLaunchBtn.disabled = false;
      }
    });

    refreshBtn.addEventListener("click", async () => {
      if (!activeSession) return;
      refreshBtn.disabled = true;
      try {
        const response = await fetch(`/api/sessions/${encodeURIComponent(activeSession.session_id)}`);
        const status = await response.json();
        if (!response.ok) {
          setAlert(statusFeedback, "error", status.detail || "Could not retrieve verification status.");
          return;
        }
        if (status.verified) {
          setAlert(statusFeedback, "success", "Digio has approved this verification.");
        } else if (status.final) {
          setAlert(statusFeedback, "error", `Digio verification status: ${status.status}.`);
        } else {
          setAlert(statusFeedback, "info", "Digio is still processing. Refresh again in a moment.");
        }
      } catch (_err) {
        setAlert(statusFeedback, "error", "Could not retrieve verification status.");
      } finally {
        refreshBtn.disabled = false;
      }
    });

    resetBtn.addEventListener("click", () => {
      activeSession = null;
      sessionPanel.classList.add("hidden");
      setAlert(statusFeedback, "", "");
      setAlert(formFeedback, "", "");
      digioLaunchBtn.disabled = false;
    });
  </script>
</body>
</html>
"""


def render_kyc_page(csp_nonce: str) -> str:
    return _HTML_TEMPLATE.replace("__CSP_NONCE__", csp_nonce)
