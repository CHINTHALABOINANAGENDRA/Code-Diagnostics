const $ = (id) => document.getElementById(id);
let authMode = "login";

$("authSwitch").addEventListener("click", () => {
  authMode = authMode === "login" ? "register" : "login";
  $("authTitle").textContent = authMode === "login" ? "Sign in" : "Create account";
  $("authCopy").textContent = authMode === "login"
    ? "Sign in to analyze code and save your history."
    : "Create an account to keep your analysis history private.";
  $("authSubmit").textContent = authMode === "login" ? "Sign in" : "Create account";
  $("password").autocomplete = authMode === "login" ? "current-password" : "new-password";
  $("authSwitch").textContent = authMode === "login" ? "Create an account" : "Already have an account?";
  $("authError").hidden = true;
});

$("authForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = $("authSubmit");
  submit.disabled = true;
  $("authError").hidden = true;
  try {
    const endpoint = authMode === "login" ? "/api/login" : "/api/register";
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: $("email").value, password: $("password").value }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Authentication failed.");
    window.location.replace("/");
  } catch (error) {
    $("authError").textContent = error.message;
    $("authError").hidden = false;
  } finally {
    submit.disabled = false;
  }
});
