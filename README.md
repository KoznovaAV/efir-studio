<h1 align="center">EFIR Studio</h1>

<p align="center">
  <img alt="Неоновая кинолента превращается в звуковую волну" src="docs/media/efir-cover.jpg">
</p>

<p align="center">
  Локальная студия коротких роликов. Собирайте видео из своих сцен или создавайте вертикальный MP4 из промпта со сценарием, движением камеры, озвучкой и звуками.
</p>

<p align="center">
  <a href="docs/releases/v0.2/RELEASE_CHECKLIST.md"><img alt="Версия v0.2, пилот" src="https://img.shields.io/badge/EFIR-v0.2%20pilot-7A43CF?style=for-the-badge&amp;labelColor=471F8A"></a>
  <a href="#запуск-на-windows"><img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-106CA6?style=for-the-badge&amp;labelColor=094A72&amp;logo=python&amp;logoColor=white"></a>
  <a href="docs/releases/v0.2/AI_SETUP_GUIDE.md"><img alt="Ollama локально" src="https://img.shields.io/badge/Ollama-local-AB287C?style=for-the-badge&amp;labelColor=751453&amp;logo=ollama&amp;logoColor=white"></a>
  <a href="#материалы-и-сохранение"><img alt="FFmpeg и MP4" src="https://img.shields.io/badge/FFmpeg-MP4-007B6E?style=for-the-badge&amp;labelColor=07574F&amp;logo=ffmpeg&amp;logoColor=white"></a>
  <a href="LICENSE"><img alt="Лицензия MIT" src="https://img.shields.io/badge/License-MIT-B44E13?style=for-the-badge&amp;labelColor=803503"></a>
</p>

<p align="center">
  <a href="#запуск-на-windows">Запуск</a> ·
  <a href="#ролик-из-промпта">Ролик из промпта</a> ·
  <a href="#локальный-api">API и Postman</a> ·
  <a href="docs/university/SUBMISSION_18_DEC.md">Учебный комплект</a> ·
  <a href="#релизы">Релизы</a>
</p>

<p align="center">
  <a href="docs/media/efir-editor.jpg"><img width="45%" alt="Окно EFIR Studio с редактором сцен и очередью задач" src="docs/media/efir-editor.jpg"></a>
  <a href="docs/media/efir-film.jpg"><img width="49%" alt="Три кадра короткого ролика, созданного EFIR Studio" src="docs/media/efir-film.jpg"></a>
</p>
<p align="center"><sub>Редактор EFIR Studio и кадры автоматического экспорта. Нажмите на изображение, чтобы увеличить.</sub></p>

## Что умеет EFIR Studio

- **Монтаж.** Импорт клипов, изображений и реплик, порядок сцен, кадрирование, титры и фоновый звук.
- **Сценарий.** Локальный Ollama предлагает монтажные правки с предпросмотром. Отдельный режим создаёт короткий ролик целиком.
- **Озвучка.** Piper или Silero для сцен, TeraTTSv2 для пилота «ролик из промпта» при установленном движке.
- **Экспорт.** MP4 и SRT, черновое разрешение, кэширование неизменённых сцен, переносимый SQLite-проект с историей изменений.

## Запуск на Windows

Нужны Python 3.11+ с Tk для настольного интерфейса и [сборка FFmpeg](https://ffmpeg.org/download.html#build-windows) с `libx264` и AAC. Из корня репозитория запустите PowerShell. Если FFmpeg уже в PATH, достаточно второй строки. Настольное приложение и CLI используют стандартную библиотеку Python.

```powershell
$env:EFIR_FFMPEG = 'D:\Tools\ffmpeg\bin\ffmpeg.exe'
python -m efir desktop
```

1. Создайте проект SQLite и выберите формат. Доступны 9:16, 16:9 и 1:1. Полное разрешение вертикального экспорта — 1080×1920 при 25 кадрах/с. Существующий JSON-проект открывается напрямую. Кнопка **Мигрировать v0.1** копирует проект в новый каталог.
2. Добавьте клипы или изображения, задайте длительность и порядок. Для клипа можно указать начало и сохранить его звук. Добавьте файл озвучки, субтитр и заметки об источнике, модели или промпте. Режим `contain` сохраняет весь исходный кадр с полями, `cover` центрирует и обрезает края.
3. Выберите **Экспорт MP4** и откройте готовый файл из списка задач. Черновое разрешение вдвое меньше по каждой оси. Для финального экспорта снимите флажок. MP4 содержит переключаемую дорожку субтитров при наличии текста. Отдельный SRT можно открыть в редакторе или загрузить в сервис публикации.
4. Чтобы заменить материалы, откройте проект и выберите сцену. При повторном экспорте статус показывает число сцен из кэша и число заново закодированных сцен. Изменение названий, порядка или субтитров не требует перекодирования видео.

## Ролик из промпта

Для AI-режима нужен локальный профиль Windows с Ollama и заранее подготовленный TeraTTSv2. Базовые движки устанавливаются через `pwsh -File scripts/setup-ai.ps1`. После настройки запустите `pwsh -File scripts/start-studio.ps1`, введите сюжет в чат и нажмите **Создать ролик**. [Настройка движков и пример промпта](docs/releases/v0.2/AI_SETUP_GUIDE.md#ролик-из-промпта).

Пилот создаёт вертикальные истории на 10–60 секунд в служебном коридоре. Доступны иллюстрированная подача и стиль камеры наблюдения. При экспорте в новом проекте сохраняются сценарий, редактируемые сцены и `film.mp4`.

## Локальный API

```powershell
.\scripts\start-ai.ps1
py -3.13 -m efir serve-api
```

`GET /api/health` проверяет сервер EFIR. `POST /api/film/plan` принимает JSON с полем `prompt` и возвращает сцены, реплики, камеры, голоса и звуки для будущего ролика. Адрес сервера — `http://127.0.0.1:8765`. [Коллекция Postman](docs/university/postman/EFIR-Local-API.postman_collection.json) · [Результаты и инструкция](docs/university/SUBMISSION_18_DEC.md#3-postman).

## CLI

```powershell
python -m efir init '.\Первый выпуск' --sqlite --title 'Первый выпуск' --aspect 9:16
$scene = python -m efir add '.\Первый выпуск' --title 'Вступление' --visual '.\вступление.mp4' --duration 5.2 --voice '.\реплика.wav' --caption 'Мы в эфире.'
python -m efir add '.\Первый выпуск' --title 'Финал' --visual '.\финал.mp4' --duration 3.6 --source-audio
python -m efir export '.\Первый выпуск' '.\выпуск.mp4'
python -m efir edit '.\Первый выпуск' $scene --visual '.\вступление-дубль2.mp4'
python -m efir export '.\Первый выпуск' '.\выпуск.mp4' --overwrite
python -m efir srt '.\Первый выпуск' '.\выпуск.srt'
```

`list` выводит идентификаторы сцен. Подкоманды `move` и `remove` меняют порядок и состав. `init` без флага сохраняет формат v0.1 для прежних скриптов. [Команды чата, очереди и миграции](docs/releases/v0.2/USER_GUIDE.md).

## Материалы и сохранение

- Изображения: PNG, JPEG. Видео: MP4, MOV, MKV, WebM со стандартными потоками. Звук: WAV, MP3, FLAC, M4A. Поддержка декодирования зависит от сборки FFmpeg.
- Для короткого клипа последний кадр удерживается до конца сцены. Аудио приводится к длительности сцены обрезкой или дополнением тишиной. При одновременной озвучке и включённом звуке клипа используется базовый микс с ослабленным звуком клипа.
- В первой версии один субтитр на сцену. Для тонкой синхронизации после экспорта SRT используйте редактор субтитров.
- Для SQLite используйте **Переносимая копия** или `python -m efir portable ИСХОДНЫЙ НОВЫЙ`. Копируются БД, связанные материалы и MP4 завершённых задач. Для v0.1 переносите папку с `project.json` и `assets`. [Миграция и восстановление](docs/releases/v0.2/MIGRATION_GUIDE.md).
- Для ручного монтажа можно импортировать материалы из внешних инструментов. Русскую озвучку можно импортировать или поставить в очередь. [Подключение движков](docs/releases/v0.2/AI_SETUP_GUIDE.md).

## Проверки

```powershell
$env:PYTHONUTF8 = '1'
$env:EFIR_TEST_DESKTOP = '1'
python -m unittest discover -s tests -v
```

При наличии FFmpeg тесты кодируют видео и проверяют конечный MP4. Настольный тест включается переменной `EFIR_TEST_DESKTOP` на компьютере с графической сессией. Результаты и продолжение работы описаны в [состоянии проекта](docs/STATUS.md).

Порог покрытия, CLI E2E, ручные сценарии и нагрузочные измерения собраны в [учебном комплекте](docs/university/README.md). Headless-версию CLI можно запускать в [Docker Compose](docs/university/DOCKER_REPORT.md), включая экспорт в каталог на компьютере. Настольный интерфейс запускается нативно.

Материалы для преподавателя: [учебный GitLab](https://vcs.uni-dubna.ru/KAV.24/efir-studio), [GitLab CI/CD](docs/university/GITLAB_CICD_REPORT.md) и [команды для защиты](docs/university/DEFENSE_GUIDE.md).

## Релизы

Выпуски на обеих площадках создаются по тегам версии после прохождения CI. Для каждого выпуска доступны исходники и список изменений. Модели и внешние движки устанавливаются отдельно. [GitHub Releases](https://github.com/KoznovaAV/efir-studio/releases) · [GitLab Releases](https://vcs.uni-dubna.ru/KAV.24/efir-studio/-/releases) · [Журнал изменений](CHANGELOG.md) · [Как выпустить версию](docs/releases/RELEASING.md).

Код EFIR опубликован под [MIT](LICENSE). FFmpeg устанавливается или запускается отдельно по условиям его сборки.
