# Выпуск EFIR Studio

Один аннотированный тег и один раздел `CHANGELOG.md` описывают один снимок исходников на обеих площадках. `vX.Y.Z-rc.N` обозначает кандидата, `vX.Y.Z` — стабильный выпуск. GitHub отмечает кандидата как prerelease, GitLab показывает `-rc.N` в имени и теге.

1. Обновите версию в `efir/__init__.py` и добавьте в `CHANGELOG.md` заголовок `## vX.Y.Z` или `## vX.Y.Z-rc.N`. Для Python используйте форму `X.Y.ZrcN` для кандидата.
2. Проверьте раздел журнала командой `sh scripts/release-notes.sh vX.Y.Z` из корня проекта. Слейте проверенный коммит в обе основные ветки.
3. Создайте аннотированный тег на проверенном коммите, доступном в обоих репозиториях, и отправьте именно его. Существующий тег версии должен оставаться привязанным к тому же коммиту.

   ```sh
   git tag -a vX.Y.Z <commit> -m "EFIR Studio vX.Y.Z"
   git push origin refs/tags/vX.Y.Z
   git push gitlab refs/tags/vX.Y.Z
   ```

4. Откройте релизы на обеих площадках. GitHub публикует запись после тестов Windows/Linux и контейнерной проверки. GitLab создаёт запись после Quality, Unit, Integration, E2E, Coverage и Package. На обеих площадках релиз включает заметки и архивы исходников. [GitHub Releases](https://github.com/KoznovaAV/efir-studio/releases) · [GitLab Releases](https://vcs.uni-dubna.ru/KAV.24/efir-studio/-/releases).

GitLab выполняет публикацию со штатными правами задания через `release-cli`. Для GitLab нужен активный runner, доступный теговому pipeline. Существующая публикация образа в Registry относится к защищённым стабильным тегам. Запись GitLab Release создаётся отдельным заданием и доступна без Registry.
