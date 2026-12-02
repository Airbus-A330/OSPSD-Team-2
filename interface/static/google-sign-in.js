"use strict";

const target = document.getElementById("google-sign-in");
const form = document.getElementById("google-credential-form");
if (!window.google?.accounts?.id) {
    document.getElementById("google-sign-in-status").textContent = "Google sign-in could not load.";
} else {
    google.accounts.id.initialize({
        client_id: target.dataset.clientId,
        callback: function (response) {
            if (!response.credential) return;
            form.elements.namedItem("credential").value = response.credential;
            form.submit();
        }
    });
    google.accounts.id.renderButton(target, { theme: "outline" });
}
