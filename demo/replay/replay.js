const select = (selector) => document.querySelector(selector);
const play = select("#play");
const scrubber = select("#scrubber");
const picker = select("#frame-picker");
const speed = select("#speed");
const footage = select("#footage");
const records = select("#records");
const policies = { fifo: "FIFO", deadline: "Deadline-aware" };
const outcomes = {
  on_time: "On time", late: "Late", queue_full: "Queue full",
  evicted: "Evicted for newer frame", infeasible: "Insufficient time",
  expired: "Deadline passed", source_miss: "Source missed arrival",
};
const format = (number) => number === null ? "—" : `${number.toFixed(1)} ms`;

try {
  const response = await fetch("capture.json");
  if (!response.ok) throw new Error("Capture unavailable");
  const data = await response.json();
  const last = Math.ceil(Math.max(...Object.values(data).flat().map((row) => row.terminal)));
  const lanes = Object.fromEntries(Object.keys(policies).map((key) => [key, select("#" + key)]));
  let time = 0;
  let playing = false;
  let previous = null;
  let request;
  let selected = -1;
  scrubber.max = last;

  for (const lane of Object.values(lanes)) lane.append(select("#lane-template").content.cloneNode(true));
  for (const [index] of data.fifo.entries()) picker.add(new Option(String(index + 1), index));

  const shortcuts = [0, 13, 27, 41, 55, 69, 83].map((index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-label", `Jump to frame ${index + 1}`);
    button.textContent = `Frame ${index + 1}`;
    button.addEventListener("click", () => jump(index));
    select("#frame-shortcuts").append(button);
    return { button, index };
  });

  function jump(index) {
    time = data.fifo[index].release;
    pause();
    render();
  }

  function inspect(index) {
    if (index === selected) return;
    selected = index;
    picker.value = index;
    for (const shortcut of shortcuts) {
      if (shortcut.index === index) shortcut.button.setAttribute("aria-current", "true");
      else shortcut.button.removeAttribute("aria-current");
    }
    footage.style.backgroundPosition = `${(index % 12) / 11 * 100}% ${Math.floor(index / 12) / 6 * 100}%`;
    footage.setAttribute("aria-label", `Munich traffic, source frame ${index + 1}`);
    select("#frame-caption").textContent = `Frame ${index + 1} / ${data.fifo.length}`;
    records.replaceChildren(...Object.entries(policies).map(([key, name]) => {
      const row = data[key][index];
      const article = document.createElement("article");
      article.className = "record";
      const age = row.dispatch === null ? null : row.terminal - row.release;
      const values = [
        ["Released", format(row.release)], ["Dispatched", format(row.dispatch)],
        ["Terminal", format(row.terminal)], ["Result age", format(age)],
      ];
      article.innerHTML = `<b>${name}</b><strong>${outcomes[row.outcome]}</strong><dl>${values
        .map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join("")}</dl>`;
      return article;
    }));
  }

  function render() {
    scrubber.value = Math.round(time);
    select("#time").textContent = `${Math.round(time)} / ${last} ms`;
    inspect(data.fifo.findLastIndex((row) => row.release <= time));
    for (const [key, lane] of Object.entries(lanes)) {
      let queued = 0;
      let latest = null;
      const counts = { on_time: 0, late: 0, dropped: 0, source_miss: 0 };
      for (const [index, row] of data[key].entries()) {
        if (row.admission !== null && row.admission <= time && time < (row.dispatch ?? row.terminal)) queued++;
        if (row.terminal > time) continue;
        counts[row.outcome in counts ? row.outcome : "dropped"]++;
        if (row.dispatch !== null && (!latest || row.terminal > latest.row.terminal)) latest = { row, index };
      }
      lane.querySelector(".queued").textContent = `${queued} / 4`;
      lane.querySelectorAll(".queue i").forEach((box, index) => box.classList.toggle("used", index < queued));
      for (const [outcome, count] of Object.entries(counts)) lane.querySelector(`[data-count=${outcome}]`).textContent = count;
      lane.querySelector(".completion-bar span").style.width = `${counts.on_time / data[key].length * 100}%`;
      lane.querySelector(".latest").textContent = latest
        ? `Latest result: frame ${latest.index + 1}, age ${format(latest.row.terminal - latest.row.release)}`
        : "Waiting for the first result";
    }
  }

  function pause() {
    playing = false;
    cancelAnimationFrame(request);
    previous = null;
    play.textContent = time === last ? "Replay" : "Play";
  }

  function tick(now) {
    if (previous !== null) time = Math.min(last, time + (now - previous) * Number(speed.value));
    previous = now;
    render();
    if (time === last) pause();
    else request = requestAnimationFrame(tick);
  }

  play.addEventListener("click", () => {
    if (playing) return pause();
    if (time === last) time = 0;
    playing = true;
    play.textContent = "Pause";
    request = requestAnimationFrame(tick);
  });
  scrubber.addEventListener("input", () => {
    time = Number(scrubber.value);
    pause();
    render();
  });
  picker.addEventListener("change", () => jump(Number(picker.value)));
  render();
  play.disabled = scrubber.disabled = picker.disabled = false;
} catch (error) {
  const banner = select("#error");
  banner.hidden = false;
  banner.textContent = "The capture could not load. Open the replay through the local server.";
  console.error(error);
}
