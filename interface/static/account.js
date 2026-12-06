// Google Identity Services returns the credential to this same-origin form.
window.handleGoogleCredential = (response) => {
  if (!response || typeof response.credential !== "string") {
    const help = document.getElementById("google-sign-in-help");
    if (help) {
      help.textContent = "Google sign-in did not finish. Reload the page and try again.";
      help.hidden = false;
    }
    return;
  }
  const form = document.getElementById("google-sign-in");
  const credential = document.getElementById("google-credential");
  if (!form || !credential) return;
  credential.value = response.credential;
  form.requestSubmit();
};

const googleButton = document.querySelector(".g_id_signin");
const googleHelp = document.getElementById("google-sign-in-help");
if (googleButton && googleHelp) {
  const update = () => {
    googleHelp.hidden = Boolean(googleButton.querySelector("iframe, [role=button]"));
  };
  new MutationObserver(update).observe(googleButton, { childList: true, subtree: true });
  update();
}

// A cross-site OAuth return may withhold Strict cookies on its first request.
if (document.body.hasAttribute("data-restore-session")) {
  window.location.replace("/?restore=1#connections");
}
