(() => {
  const toggle = document.getElementById("krishi-toggle");
  const panel = document.getElementById("krishi-panel");
  if (!toggle || !panel) return;

  const messages = document.getElementById("krishi-messages");
  const suggestions = document.getElementById("krishi-suggestions");
  const form = document.getElementById("krishi-form");
  const input = document.getElementById("krishi-input");
  const photo = document.getElementById("krishi-photo");
  const fileName = document.getElementById("krishi-file-name");
  const language = document.getElementById("krishi-language");
  let greeted = false;

  function addBubble(text, who) {
    const bubble = document.createElement("div");
    bubble.className = `krishi-bubble ${who}`;
    bubble.textContent = text;
    messages.appendChild(bubble);
    messages.scrollTop = messages.scrollHeight;
  }

  function showSuggestions(items) {
    suggestions.replaceChildren();
    (items || []).forEach((item) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = item;
      button.addEventListener("click", () => send(item));
      suggestions.appendChild(button);
    });
  }

  async function send(text, silent = false) {
    const message = (text || "").trim();
    if (!message && !photo.files.length && !silent) return;
    if (message) addBubble(message, "user");
    else if (photo.files.length) addBubble(language.value === "kn" ? "ಫೋಟೋ ಲಗತ್ತಿಸಲಾಗಿದೆ" : "Photo attached", "user");
    showSuggestions([]);

    const body = new FormData();
    body.append("message", message);
    body.append("language", language.value);
    if (photo.files.length) body.append("photo", photo.files[0]);
    try {
      const response = await fetch("/api/farmer-assistant/chat", {
        method: "POST",
        body,
        credentials: "same-origin",
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.error || "The chat service returned an error.");
      addBubble(result.reply, "bot");
      showSuggestions(result.suggestions);
    } catch (error) {
      const offlineReply = language.value === "kn"
        ? "ಚಾಟ್ ಸೇವೆಯನ್ನು ಸಂಪರ್ಕಿಸಲಾಗಲಿಲ್ಲ. ಅಪ್ಲಿಕೇಶನ್ ಸಂಪರ್ಕ ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ. ನಿಮ್ಮ ಸಂದೇಶ ತಲುಪಿದೆಯೇ ಎಂದು ಖಚಿತವಿಲ್ಲ."
        : "I couldn't connect to the chat service. Please check your connection and retry. I can't confirm whether your message was delivered.";
      addBubble(error instanceof TypeError ? offlineReply : (error.message || offlineReply), "bot");
    } finally {
      photo.value = "";
      fileName.textContent = "";
      input.focus();
    }
  }

  toggle.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden && !greeted) {
      greeted = true;
      send("", true);
    }
    if (!panel.hidden) input.focus();
  });
  document.getElementById("krishi-close").addEventListener("click", () => {
    panel.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
  });
  language.value = localStorage.getItem("krishimitra-language") || "en";
  language.addEventListener("change", () => {
    localStorage.setItem("krishimitra-language", language.value);
    if (greeted) send("", true);
  });
  photo.addEventListener("change", () => {
    fileName.textContent = photo.files.length ? photo.files[0].name : "";
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const message = input.value;
    input.value = "";
    send(message);
  });
  window.krishiMitraSend = send;
})();
