/* =========================================================
   cart.js
   Handles: Add to cart, update quantity, remove item, cart badge
   Requires: a hidden {% csrf_token %} input somewhere on the page
             (Django forms include one automatically; if you don't
             have a <form>, add {% csrf_token %} inside a hidden div)
   Expected Django endpoints (adjust to match your urls.py):
     POST /cart/add/<product_id>/
     POST /cart/update/<item_id>/      body: { quantity: n }
     POST /cart/remove/<item_id>/
     GET  /cart/count/                 -> { count: n }
   ========================================================= */

document.addEventListener("DOMContentLoaded", function () {
    initAddToCartButtons();
    initQuantityControls();
    initRemoveButtons();
});

/* ---------- Helpers ---------- */

function getCSRFToken() {
    const input = document.querySelector("[name=csrfmiddlewaretoken]");
    if (input) return input.value;

    // fallback: read from cookie (Django default cookie name)
    const match = document.cookie.match(/csrftoken=([^;]+)/);
    return match ? match[1] : "";
}

function postJSON(url, data = {}) {
    return fetch(url, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCSRFToken(),
            "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify(data),
    }).then((res) => {
        if (!res.ok) throw new Error("Request failed: " + res.status);
        return res.json();
    });
}

function showToast(message, isError = false) {
    let toast = document.getElementById("cart-toast");
    if (!toast) {
        toast = document.createElement("div");
        toast.id = "cart-toast";
        document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.className = isError ? "cart-toast cart-toast-error" : "cart-toast cart-toast-success";
    toast.classList.add("show");
    setTimeout(() => toast.classList.remove("show"), 2500);
}

function updateCartBadge(count) {
    const badge = document.querySelector(".cart-count-badge");
    if (!badge) return;
    badge.textContent = count;
    badge.style.display = count > 0 ? "inline-flex" : "none";
}

/* ---------- Add to cart ---------- */

function initAddToCartButtons() {
    document.querySelectorAll(".btn-add-to-cart").forEach((btn) => {
        btn.addEventListener("click", function () {
            const productId = this.dataset.productId;
            const qtyInput = document.querySelector(
                `.qty-input[data-product-id="${productId}"]`
            );
            const quantity = qtyInput ? parseInt(qtyInput.value) || 1 : 1;

            this.disabled = true;
            const originalText = this.textContent;
            this.textContent = "Adding...";

            postJSON(`/cart/add/${productId}/`, { quantity })
                .then((data) => {
                    updateCartBadge(data.cart_count);
                    showToast(data.message || "Added to cart");
                })
                .catch(() => showToast("Could not add to cart", true))
                .finally(() => {
                    this.disabled = false;
                    this.textContent = originalText;
                });
        });
    });
}

/* ---------- Quantity +/- controls (on cart page) ---------- */

function initQuantityControls() {
    document.querySelectorAll(".qty-increase").forEach((btn) => {
        btn.addEventListener("click", function () {
            changeQuantity(this.dataset.itemId, 1);
        });
    });

    document.querySelectorAll(".qty-decrease").forEach((btn) => {
        btn.addEventListener("click", function () {
            changeQuantity(this.dataset.itemId, -1);
        });
    });
}

function changeQuantity(itemId, delta) {
    const row = document.querySelector(`.cart-row[data-item-id="${itemId}"]`);
    if (!row) return;

    const qtyEl = row.querySelector(".qty-value");
    let currentQty = parseInt(qtyEl.textContent) || 1;
    let newQty = currentQty + delta;

    if (newQty < 1) return; // use remove button instead of going to 0

    postJSON(`/cart/update/${itemId}/`, { quantity: newQty })
        .then((data) => {
            qtyEl.textContent = newQty;
            row.querySelector(".item-subtotal").textContent = data.item_subtotal;
            document.querySelector(".cart-total").textContent = data.cart_total;
            updateCartBadge(data.cart_count);
        })
        .catch(() => showToast("Could not update quantity", true));
}

/* ---------- Remove item ---------- */

function initRemoveButtons() {
    document.querySelectorAll(".btn-remove-item").forEach((btn) => {
        btn.addEventListener("click", function () {
            const itemId = this.dataset.itemId;
            const row = document.querySelector(`.cart-row[data-item-id="${itemId}"]`);

            postJSON(`/cart/remove/${itemId}/`)
                .then((data) => {
                    if (row) row.remove();
                    document.querySelector(".cart-total").textContent = data.cart_total;
                    updateCartBadge(data.cart_count);
                    showToast("Item removed");

                    if (data.cart_count === 0) {
                        const cartBody = document.querySelector(".cart-items");
                        if (cartBody) {
                            cartBody.innerHTML = '<p class="cart-empty">Your cart is empty.</p>';
                        }
                    }
                })
                .catch(() => showToast("Could not remove item", true));
        });
    });
}
