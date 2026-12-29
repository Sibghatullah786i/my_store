document.addEventListener("DOMContentLoaded", function () {
    const form = document.getElementById("payment-form");
    if (!form) return;

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        const button = form.querySelector('button[type="submit"]');
        const errorBox = document.getElementById("payment-error");
        const buttonLabel = "Pay with Card via Safepay";
        if (button) {
            button.disabled = true;
            button.textContent = "Connecting to Safepay...";
        }
        if (errorBox) {
            errorBox.textContent = "";
            errorBox.classList.remove("show");
        }

        try {
            const csrfToken = form.querySelector("[name=csrfmiddlewaretoken]")?.value;
            if (!csrfToken) {
                throw new Error("The security token is missing. Refresh the page and try again.");
            }

            const response = await fetch(form.dataset.sessionUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "X-CSRFToken": csrfToken,
                    "Accept": "application/json",
                    "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                },
                body: new URLSearchParams({
                    payment_method: "Safepay",
                    csrfmiddlewaretoken: csrfToken,
                }),
            });

            let result;
            try {
                result = await response.json();
            } catch {
                throw new Error(
                    response.ok
                        ? "Safepay returned an invalid response."
                        : `Unable to start Safepay checkout (HTTP ${response.status}).`
                );
            }
            if (!response.ok) {
                throw new Error(
                    result &&
                        typeof result === "object" &&
                        typeof result.detail === "string"
                        ? result.detail
                        : `Unable to start Safepay checkout (HTTP ${response.status}).`
                );
            }
            if (
                !result ||
                typeof result !== "object" ||
                typeof result.checkout_url !== "string" ||
                !result.checkout_url
            ) {
                throw new Error("Safepay did not return a checkout URL.");
            }

            const checkoutUrl = new URL(result.checkout_url);
            if (
                checkoutUrl.protocol !== "https:" ||
                !(
                    checkoutUrl.hostname === "getsafepay.com" ||
                    checkoutUrl.hostname.endsWith(".getsafepay.com")
                )
            ) {
                throw new Error("Safepay returned an invalid checkout URL.");
            }

            window.location.assign(checkoutUrl.href);
        } catch (error) {
            const message =
                error instanceof Error
                    ? error.message
                    : "Unable to start Safepay checkout.";
            if (errorBox) {
                errorBox.textContent = message;
                errorBox.classList.add("show");
            } else {
                window.alert(message);
            }
            if (button) {
                button.disabled = false;
                button.textContent = buttonLabel;
            }
        }
    });
});
