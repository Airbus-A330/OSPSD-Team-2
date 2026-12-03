// Google Identity Services returns the credential to this same-origin form.
window.handleGoogleCredential = (response) => {
  if (!response || typeof response.credential !== "string") return;
  const form = document.getElementById("google-sign-in");
  const credential = document.getElementById("google-credential");
  if (!form || !credential) return;
  credential.value = response.credential;
  form.requestSubmit();
};
