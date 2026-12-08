// AI assistant chat: sends the sentence to the server and shows the answer and the flight cards.
(function () {
  var chat = document.getElementById("chat");
  if (!chat) return;
  var log = document.getElementById("chat-log"), form = document.getElementById("chat-form"),
      input = document.getElementById("chat-text"), send = document.getElementById("chat-send"),
      chips = document.getElementById("chat-chips"), clear = document.getElementById("chat-clear");
  var KEY = "assistantLog";
  var greeting = log.innerHTML;          // the first bot message from the template

  function save() { try { sessionStorage.setItem(KEY, log.innerHTML); } catch (e) {} }
  function bottom() { log.scrollTop = log.scrollHeight; }

  // keep the conversation when the page is reloaded (for example after clicking Buy and coming back)
  try { var old = sessionStorage.getItem(KEY); if (old) { log.innerHTML = old; chips.hidden = true; } } catch (e) {}
  bottom();

  function addMessage(kind, text, html) {
    var msg = document.createElement("div");
    msg.className = "msg " + kind;
    var bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;           // textContent: text from the model can never run as HTML
    msg.appendChild(bubble);
    if (html) {                          // the flight cards are rendered by our own server template
      var box = document.createElement("div");
      box.className = "results";
      box.innerHTML = html;
      msg.appendChild(box);
    }
    log.appendChild(msg);
    bottom();
    return msg;
  }

  function typing() {
    var msg = document.createElement("div");
    msg.className = "msg bot typing";
    msg.innerHTML = '<div class="bubble"><i></i><i></i><i></i></div>';
    log.appendChild(msg);
    bottom();
    return msg;
  }

  function ask(text) {
    if (!text) return;
    chips.hidden = true;
    addMessage("user", text);
    input.value = "";
    send.disabled = true;
    var wait = typing();
    fetch(chat.dataset.ask, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text })
    }).then(function (r) {
      if (r.redirected || r.status === 401) { window.location.href = r.url; throw new Error("login"); }
      return r.json();
    }).then(function (data) {
      wait.remove();
      addMessage("bot", data.reply || data.error || "Sorry, something went wrong.", data.html);
    }).catch(function (e) {
      wait.remove();
      if (e.message !== "login") addMessage("bot", "Sorry, I could not reach the server. Please try again.");
    }).then(function () { send.disabled = false; input.focus(); save(); });
  }

  form.addEventListener("submit", function (e) { e.preventDefault(); ask(input.value.trim()); });
  chips.addEventListener("click", function (e) {
    if (e.target.classList.contains("chip")) ask(e.target.textContent.trim());
  });
  clear.addEventListener("click", function () {
    log.innerHTML = greeting; chips.hidden = false;
    try { sessionStorage.removeItem(KEY); } catch (e) {}
    fetch(chat.dataset.ask.replace(/ask$/, "reset"), { method: "POST", credentials: "same-origin" });
  });
})();
