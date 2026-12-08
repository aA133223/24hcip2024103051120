(function () {
  var msgList = document.getElementById("msg-list");
  var onlineList = document.getElementById("online-list");
  var onlineCount = document.getElementById("online-count");
  var form = document.getElementById("send-form");
  var input = document.getElementById("content");
  var tip = document.getElementById("tip");
  var historyBtn = document.getElementById("history-btn");
  var historyList = document.getElementById("history-list");
  var historyTip = document.getElementById("history-tip");
  var banner = document.getElementById("banner");

  var oldestHotIdem = null;
  var historyCursor = null;
  var historyEnded = false;

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function buildMessageItem(m) {
    var li = document.createElement("li");
    li.className = "msg-item";
    var meta = document.createElement("div");
    meta.className = "meta";
    var nick = document.createElement("span");
    nick.className = "nick";
    nick.textContent = m.nickname;
    meta.appendChild(nick);
    meta.appendChild(document.createTextNode(" · " + m.sent_at));
    var content = document.createElement("div");
    content.className = "content";
    content.textContent = m.content;
    li.appendChild(meta);
    li.appendChild(content);
    return li;
  }

  function renderMessages(items) {
    clearNode(msgList);
    oldestHotIdem = items.length ? items[items.length - 1].idem_key : null;
    if (!items.length) {
      var empty = document.createElement("li");
      empty.className = "msg-item";
      empty.textContent = "暂无消息";
      msgList.appendChild(empty);
      return;
    }
    items.forEach(function (m) {
      msgList.appendChild(buildMessageItem(m));
    });
  }

  function renderOnline(members) {
    clearNode(onlineList);
    onlineCount.textContent = members.length;
    members.forEach(function (name) {
      var li = document.createElement("li");
      li.textContent = name;
      onlineList.appendChild(li);
    });
  }

  function renderDegraded(text) {
    if (!banner) {
      return;
    }
    if (text) {
      banner.textContent = text;
      banner.style.display = "block";
    } else {
      banner.textContent = "";
      banner.style.display = "none";
    }
  }

  function poll() {
    fetch("/api/messages")
      .then(function (res) {
        if (res.status === 401) {
          window.location.href = "/login";
          return null;
        }
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.ok) {
          return;
        }
        renderMessages(data.messages);
        renderOnline(data.online);
        renderDegraded(data.degraded);
      })
      .catch(function () {
        tip.textContent = "网络异常，稍后自动重试";
      });
  }

  function appendHistory(items) {
    items.forEach(function (m) {
      historyList.appendChild(buildMessageItem(m));
    });
  }

  function loadHistory() {
    if (historyEnded) {
      return;
    }
    var url = "/api/history";
    if (historyCursor !== null) {
      url += "?before=" + historyCursor;
    } else if (oldestHotIdem) {
      url += "?before_idem=" + encodeURIComponent(oldestHotIdem);
    }
    fetch(url)
      .then(function (res) {
        if (res.status === 401) {
          window.location.href = "/login";
          return null;
        }
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.ok) {
          return;
        }
        if (data.pending) {
          historyTip.textContent = "最新消息正在归档，请稍后再试";
          return;
        }
        appendHistory(data.messages);
        if (data.messages.length) {
          historyCursor = data.next_before;
        }
        if (data.reached_end) {
          historyEnded = true;
          historyBtn.disabled = true;
          historyTip.textContent = "已是最早一页";
        } else {
          historyTip.textContent = "";
        }
      })
      .catch(function () {
        historyTip.textContent = "加载失败，请重试";
      });
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var content = input.value;
    if (!content.trim()) {
      tip.textContent = "消息内容不能为空";
      return;
    }
    fetch("/api/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: content })
    })
      .then(function (res) {
        return res.json().then(function (data) {
          return { status: res.status, data: data };
        });
      })
      .then(function (result) {
        if (result.status === 401) {
          window.location.href = "/login";
          return;
        }
        if (!result.data.ok) {
          tip.textContent = result.data.error;
          return;
        }
        tip.textContent = "";
        input.value = "";
        poll();
      })
      .catch(function () {
        tip.textContent = "发送失败，请重试";
      });
  });

  historyBtn.addEventListener("click", loadHistory);

  setInterval(poll, 3000);
  poll();
})();
