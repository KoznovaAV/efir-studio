"use strict";

const byId = (id) => document.getElementById(id);
const voices = [
  {id: "ru_alexandr", label: "Александр", presentation: "male"},
  {id: "ru_zhadyra", label: "Жадыра", presentation: "female"},
  {id: "ru_m5", label: "Tera · ru_m5", presentation: "male"},
  {id: "ru_f1", label: "Tera · ru_f1", presentation: "female"}
];
const actors = [
  {name: "Диспетчер", hint: "Серьёзный, низкий голос по запросу", suggested: "ru_alexandr", locked: false},
  {name: "Журналистка", hint: "Естественная и эмоциональная подача по запросу", suggested: "ru_f1", locked: false},
  {name: "Неизвестный", hint: "Радиоискажение после генерации", suggested: "ru_m5", locked: false}
];
const lines = [
  [0, "Контроль, на частоте снова появился сигнал."],
  [1, "Вы уверены, что источник внутри станции?"],
  [2, "Вы слышите меня?" ],
  [0, "Перекройте канал. Пусть говорит только дежурный."]
];
const messages = {
  auto: "План предлагает голоса. Переключитесь в смешанный режим, чтобы заменить или закрепить выбор.",
  mixed: "Можно принять предложения, заменить отдельный голос и закрепить его за персонажем.",
  manual: "Выберите голос каждого персонажа из каталога."
};
const say = (text) => { byId("message").textContent = text; };
const nameOf = (value) => voices.find((entry) => entry.id === value)?.label || "Требуется назначение";
const choice = (actor) => actor.selected ?? (byId("routing").value === "manual" ? "" : actor.suggested);

function text(tag, value, className = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  node.className = className;
  return node;
}
function button(label, handler) {
  const control = text("button", label);
  control.addEventListener("click", handler);
  return control;
}

function render() {
  const mode = byId("routing").value;
  const filter = byId("filter").value;
  byId("routing-help").textContent = messages[mode];
  byId("actors").replaceChildren(...actors.map((actor) => {
    const card = text("article", "", "sample");
    card.append(text("h3", actor.name), text("p", actor.hint, "hint"));
    const assigned = choice(actor);
    const picker = document.createElement("select");
    picker.setAttribute("aria-label", "Голос персонажа " + actor.name);
    picker.append(new Option("Выберите голос", ""));
    for (const voice of voices) {
      if (filter === "all" || voice.presentation === filter || voice.id === assigned) {
        picker.append(new Option(voice.label, voice.id));
      }
    }
    picker.value = assigned;
    picker.disabled = mode === "auto" || actor.locked;
    picker.addEventListener("change", () => { actor.selected = picker.value; render(); });
    const toggle = button(actor.locked ? "Открепить" : "Закрепить", () => {
      actor.selected = assigned;
      actor.locked = !actor.locked;
      render();
    });
    toggle.disabled = !assigned || mode === "auto";
    const preview = button("Прослушать образец", () => {
      const sample = window.EFIR_VOICES?.cases
        ?.find((item) => item.id === "T01")?.samples
        ?.find((item) => item.arm === "auto" && item.voice === assigned);
      if (!sample) {
        say("Для выбранного варианта локальный образец в этом макете недоступен.");
        return;
      }
      let player = card.querySelector("audio");
      if (!player) {
        player = document.createElement("audio");
        player.controls = true;
        card.append(player);
      }
      player.src = sample.file;
      player.play().catch(() => say("Нажмите кнопку воспроизведения в плеере."));
    });
    preview.disabled = !assigned;
    const tools = text("div", "", "toolbar");
    tools.append(picker, preview, toggle);
    card.append(tools, text("p", actor.locked ? "Голос закреплён" : "Голос не закреплён", "tag"),
      button("В библиотеку", () => say("В будущем профиль «" + actor.name + "» здесь сохранится с голосом «" + nameOf(assigned) + "».")),
      button("Все реплики", () => say("Будут поставлены в очередь реплики персонажа «" + actor.name + "».")));
    return card;
  }));
  byId("lines").replaceChildren(...lines.map(([actor, line], index) => {
    const block = text("div", "", "line");
    const settings = document.createElement("details");
    settings.append(text("summary", "Расширенные настройки"));
    const editor = document.createElement("textarea");
    editor.value = line;
    editor.rows = 2;
    editor.setAttribute("aria-label", "Текст и ручное ударение");
    const advanced = text("div", "", "toolbar");
    for (const [name, value, step, min, max] of [["Скорость", 1, .05, .5, 2], ["Пауза, мс", 0, 50, 0, 10000]]) {
      const group = text("label", name);
      const input = document.createElement("input");
      Object.assign(input, {type: "number", value, step, min, max});
      group.append(input);
      advanced.append(group);
    }
    const effects = text("label", "Эффект");
    const options = document.createElement("select");
    options.append(...["Без эффекта", "Радио", "Телефон", "Эхо"].map((option) => new Option(option)));
    effects.append(options);
    advanced.append(effects);
    settings.append(editor, advanced, text("p", "Стили появятся для подтверждённых возможностей выбранного профиля.", "hint"));
    block.append(text("strong", actors[actor].name + " · " + nameOf(choice(actors[actor]))),
      text("p", line, "phrase"), button("Перегенерировать", () => say("В очередь попадёт реплика " + (index + 1) + ".")), settings);
    return block;
  }));
}
byId("routing").addEventListener("change", render);
byId("filter").addEventListener("change", render);
render();
