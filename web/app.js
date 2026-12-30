const form = document.querySelector("#chat-form");
const input = document.querySelector("#message");
const subtitle = document.querySelector("#subtitle");
const core = document.querySelector("#core");
const micButton = document.querySelector("#mic-button");
const confirmation = document.querySelector("#confirmation");
const confirmationPrompt = document.querySelector("#confirmation-prompt");
const confirmYes = document.querySelector("#confirm-yes");
const confirmNo = document.querySelector("#confirm-no");

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let speechAnimationFrame = null;
let speechStartedAt = 0;
let speechBoundaryEnergy = 0;
let typewriterFrame = null;
let confirmationPending = false;
let confirmationAsked = false;

function typewriterSubtitle(text) {
  if (typewriterFrame !== null) cancelAnimationFrame(typewriterFrame);
  subtitle.textContent = "";
  let index = 0;
  let lastStep = performance.now();

  const reveal = (now) => {
    if (now - lastStep >= 1000 / 20) {
      subtitle.textContent += text[index] || "";
      index += 1;
      lastStep = now;
    }
    if (index < text.length) {
      typewriterFrame = requestAnimationFrame(reveal);
    } else {
      typewriterFrame = null;
    }
  };
  typewriterFrame = requestAnimationFrame(reveal);
}

function speak(text) {
  if (!("speechSynthesis" in window)) {
    subtitle.textContent = text;
    return;
  }
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.rate = 1;
  utterance.pitch = 1;
  utterance.onstart = () => {
    core.classList.add("speaking");
    startSpeechAnimation();
  };
  utterance.onboundary = (event) => {
    if (event.name === "word" || event.name === "sentence") {
      speechBoundaryEnergy = Math.min(1, speechBoundaryEnergy + 0.7);
    }
  };
  utterance.onend = stopSpeechPulse;
  utterance.onerror = stopSpeechPulse;
  window.speechSynthesis.speak(utterance);
}

function startSpeechAnimation() {
  if (speechAnimationFrame !== null) cancelAnimationFrame(speechAnimationFrame);
  speechStartedAt = performance.now();
  speechBoundaryEnergy = 0;

  const animate = (now) => {
    if (!core.classList.contains("speaking")) return;
    const elapsed = (now - speechStartedAt) / 1000;
    const slowWave = Math.sin(elapsed * 3.2);
    const detailWave = Math.sin(elapsed * 5.7);
    const scale = 1 + 0.015 * slowWave + 0.007 * detailWave + speechBoundaryEnergy * 0.018;
    const brightness = 1 + 0.018 * slowWave + 0.012 * speechBoundaryEnergy;
    core.style.transform = `scale(${scale.toFixed(4)})`;
    core.style.filter = `brightness(${brightness.toFixed(4)})`;
    speechBoundaryEnergy *= 0.94;
    speechAnimationFrame = requestAnimationFrame(animate);
  };
  speechAnimationFrame = requestAnimationFrame(animate);
}

function stopSpeechPulse() {
  if (speechAnimationFrame !== null) {
    cancelAnimationFrame(speechAnimationFrame);
    speechAnimationFrame = null;
  }
  core.classList.remove("speaking");
  core.style.transition = "transform 480ms cubic-bezier(.22,.61,.36,1), filter 480ms ease";
  core.style.transform = "scale(1)";
  core.style.filter = "brightness(1)";
  window.setTimeout(() => {
    core.style.transition = "";
  }, 500);
}

async function answerConfirmation(allowed) {
  try {
    await fetch("/api/confirmation", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({allowed}),
    });
  } finally {
    confirmationPending = false;
    confirmationAsked = false;
    confirmation.hidden = true;
  }
}

async function pollConfirmation() {
  try {
    const response = await fetch("/api/confirmation");
    const payload = await response.json();
    if (payload.pending) {
      confirmation.hidden = false;
      confirmationPrompt.textContent = payload.prompt;
      confirmationPending = true;
      if (!confirmationAsked) {
        confirmationAsked = true;
        typewriterSubtitle(payload.prompt);
        speak(payload.prompt);
      }
    } else if (confirmationPending) {
      confirmationPending = false;
      confirmationAsked = false;
      confirmation.hidden = true;
    }
  } catch (_) {}
}

confirmYes.addEventListener("click", () => answerConfirmation(true));
confirmNo.addEventListener("click", () => answerConfirmation(false));

async function sendMessage(message) {
  const text = message.trim();
  if (!text) return;
  input.value = "";
  subtitle.textContent = "Thinking...";
  core.classList.remove("speaking");
  core.classList.add("thinking");

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({message: text}),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Request failed");
    typewriterSubtitle(payload.response);
    speak(payload.response);
  } catch (error) {
    const message = error.message || "The request failed.";
    typewriterSubtitle(message);
    speak(message);
  } finally {
    core.classList.remove("thinking");
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage(input.value);
});

if (SpeechRecognition) {
  recognition = new SpeechRecognition();
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.lang = "en-US";

  recognition.onstart = () => {
    micButton.classList.add("listening");
    subtitle.textContent = "Listening...";
  };
  recognition.onresult = (event) => {
    input.value = Array.from(event.results)
      .map((result) => result[0].transcript)
      .join("");
  };
  recognition.onend = () => {
    micButton.classList.remove("listening");
    const spoken = input.value.trim();
    if (confirmationPending && spoken) {
      input.value = "";
      const normalized = spoken.toLowerCase();
      if (/\b(permit|yes|approve|allow|confirm|go ahead)\b/.test(normalized)) {
        answerConfirmation(true);
      } else if (/\b(deny|no|reject|cancel|stop)\b/.test(normalized)) {
        answerConfirmation(false);
      }
    } else if (spoken) {
      sendMessage(spoken);
    }
  };
  recognition.onerror = (event) => {
    micButton.classList.remove("listening");
    subtitle.textContent = `Microphone unavailable: ${event.error}`;
  };
  micButton.addEventListener("click", () => {
    try {
      recognition.start();
    } catch (_) {}
  });
} else {
  micButton.disabled = true;
  micButton.title = "Speech recognition is not supported by this browser";
}

setInterval(pollConfirmation, 200);
