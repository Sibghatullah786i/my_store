/* =========================================================
   payment.js
   Handles: gateway selection UI + redirect/loading state on
            the payment_select.html and payment_processing.html
            pages. The actual hash generation and gateway POST
            happen server-side in payments/views.py — this file
            only manages the UI + form submit.
   ========================================================= */

document.addEventListener("DOMContentLoaded", function () {
    initGatewaySelection();
    initPaymentFormSubmit();
    autoRedirectIfProcessing();
});

/* ---------- Gateway selection cards ---------- */

function initGatewaySelection() {
    const cards = document.querySelectorAll(".gateway-card");
    if (!cards.length) return;

    cards.forEach((card) => {
        card.addEventListener("click", function () {
            cards.forEach((c) => c.classList.remove("selected"));
            this.classList.add("selected");

            const radio = this.querySelector('input[type="radio"]');
            if (radio) radio.checked = true;

            const continueBtn = document.getElementById("btn-continue-payment");
            if (continueBtn) continueBtn.disabled = false;
        });
    });

    // if one is pre-checked (e.g. only one gateway available), reflect it
    const preChecked = document.querySelector('.gateway-card input[type="radio"]:checked');
    if (preChecked) {
        preChecked.closest(".gateway-card").classList.add("selected");
        const continueBtn = document.getElementById("btn-continue-payment");
        if (continueBtn) continueBtn.disabled = false;
    }
}

/* ---------- Payment form submit (redirect to gateway) ---------- */

function initPaymentFormSubmit() {
    const form = document.getElementById("payment-form");
    if (!form) return;

    form.addEventListener("submit", function (e) {
        const selected = form.querySelector('input[name="gateway"]:checked');
        if (!selected) {
            e.preventDefault();
            showPaymentError("Please select a payment method to continue.");
            return;
        }

        // show the "redirecting..." state and disable the button
        // to prevent double submission while Django builds the
        // hashed payload and redirects to the gateway's hosted page
        const submitBtn = form.querySelector('button[type="submit"]');
        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.textContent = "Redirecting to " + selected.value + "...";
        }

        showProcessingOverlay();
        // form submits normally (server-side redirect handles the rest)
    });
}

function showPaymentError(message) {
    let box = document.getElementById("payment-error");
    if (!box) {
        box = document.createElement("div");
        box.id = "payment-error";
        box.className = "payment-error-box";
        const form = document.getElementById("payment-form");
        form.parentNode.insertBefore(box, form);
    }
    box.textContent = message;
    box.classList.add("show");
    setTimeout(() => box.classList.remove("show"), 3000);
}

function showProcessingOverlay() {
    const overlay = document.getElementById("payment-overlay");
    if (overlay) overlay.classList.add("active");
}

/* ---------- Processing page auto-poll (optional) ----------
   If payment_processing.html shows a spinner while waiting for
   the gateway's callback to confirm the order, this polls order
   status every few seconds and redirects once it's confirmed.
   Requires endpoint: GET /orders/<order_id>/status/ -> {status: "..."}
------------------------------------------------------------- */

function autoRedirectIfProcessing() {
    const statusEl = document.getElementById("order-status-poller");
    if (!statusEl) return;

    const orderId = statusEl.dataset.orderId;
    const successUrl = statusEl.dataset.successUrl;
    const failedUrl = statusEl.dataset.failedUrl;

    const poll = setInterval(() => {
        fetch(`/orders/${orderId}/status/`)
            .then((res) => res.json())
            .then((data) => {
                if (data.status === "Paid") {
                    clearInterval(poll);
                    window.location.href = successUrl;
                } else if (data.status === "Failed" || data.status === "Cancelled") {
                    clearInterval(poll);
                    window.location.href = failedUrl;
                }
                // if still "Pending", keep polling
            })
            .catch(() => {
                // network hiccup — keep polling, don't kill the loop
            });
    }, 3000);

    // safety timeout: stop polling after 2 minutes so it doesn't run forever
    setTimeout(() => clearInterval(poll), 120000);
}
