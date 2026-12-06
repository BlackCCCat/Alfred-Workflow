# 万象 Rime 更新

Alfred Workflow，用于更新 Rime 万象方案、词库和语法模型。

## 配置

导入 Workflow 后先打开 `Configure Workflow...`：

- 输入法引擎：`squirrel`、`cobra` 或 `fcitx5`
- 下载源：默认 `CNB`，也可切换到 `GitHub`
- GitHub 下载加速：可选。选择 GitHub 源时，可使用 `gh-proxy.com`
- CNB / GitHub Token：可选，选择 CNB 源时作为 CNB Token 请求 CNB API 并读取 sha256；选择 GitHub 源时作为 GitHub Token 请求 GitHub API
- 方案类型：标准版、墨奇、小鹤、自然码、虎码、五笔、汉心、首右
- Rime 用户目录：可选，留空时按输入法引擎自动判断
- 排除文件列表路径：可选，留空时使用 Workflow 目录下的 `cache/user_exclude_file.txt`

默认目录：

- 鼠须管 Squirrel：`~/Library/Rime`
- 元书 Cobra：`~/Library/Application Support/com.ihsiao.inputmethod.Cobra/RimeUserData`
- 小企鹅 Fcitx5：`~/.local/share/fcitx5/rime`

## 用法

- `rimew`：打开更新菜单
- `rimes`：选择并更新方案
- `rimed`：选择并更新词库
- `rimem`：更新语法模型
- `rimeall`：自动更新方案、词库、模型
- `rimef`：手动触发重新部署
- `rimee`：切换当前使用的输入法引擎
- `rimew -> 切换输入法`：直接打开引擎选择列表

更新成功后会把方案更新记录写入当前输入法用户目录下的 `custom/update_records.json`，并把本次实际复制的文件清单写入 Workflow 目录下的 `cache/alfred_copied_files.json`。`update_records.json` 会保留历史记录：当前版本放在 `current`，旧版本追加到 `history`，不会只覆盖成最后一条。

主菜单里的“切换输入法”会直接打开引擎选择列表，选完后会把当前引擎写入 Workflow 目录下的运行时状态文件；后续所有更新都会使用该引擎对应的输入法目录与记录文件。你也可以恢复到 Workflow 配置里的默认输入法。

下一次更新同一组件时，会先读取 Workflow 目录下的 `cache/alfred_copied_files.json`，按当前输入法、下载源和方案类型分开处理，只删除“上次复制过、这次不再复制、且不在排除列表中”的文件，避免旧版本残留，也避免误删用户排除文件。

使用 `rimeall` 自动更新全部内容时，会先根据本地记录判断方案、词库和模型是否需要更新；只有存在更新时才下载并在完成后自动触发部署。单项更新会直接重新下载并刷新本地记录。

在 `rimew` 中选择“查看当前配置”会进入信息页，显示当前配置和本地记录。

执行 `rimes`、`rimed`、`rimem` 和 `rimeall` 时会打开 Text View 进度页。实际任务在后台执行，日志写入 `cache/tasks/`，Text View 会自动刷新显示下载、解压、复制和部署进度。

下载中断时会自动重试，并把未完成的文件保存在 Workflow 的 `cache/downloads/`。重新运行更新命令会从已有字节续传；服务器不支持续传时会重新下载。安装成功后清除对应分片，超过 30 天的旧分片会在下次下载时清理。`rimeall` 会处理本地记录尚未匹配或仍有未完成分片的组件。

方案更新时，更新说明会单独显示在 Text View 的“更新说明”部分，不会混进日志区。`rimee` 切换输入法和 `rimef` 手动部署会直接用通知提示结果。

方案更新会尊重排除文件列表。如果配置项留空，会使用 Workflow 目录下的 `cache/user_exclude_file.txt`；如果文件不存在，会自动创建一个默认排除列表。排除列表每行一个相对 Rime 用户目录的路径，`#` 开头为注释。

## 说明

Workflow 使用 Python 标准库实现，不依赖 `requests` 等第三方包。选择 CNB 源且填写 Token 时，会使用 CNB API 获取 release 信息，并优先使用 release asset 的 sha256 作为版本判断依据；未填写 Token 时沿用原 CNB 页面 JSON 请求逻辑。GitHub 下载加速只作用于 release 文件下载，不会代理 GitHub API 请求；填写 Token 时，Token 不会发送给 GitHub 加速域名。

网络请求和断点续传均由 Python 实现。GitHub Token 为可选项；匿名访问额度用完时，可稍后重试或填写 Token。

打包时只会包含 `info.plist`、`icon.png`、`README.md` 和 `src/*.py`，不会把运行时生成的 `cache/` 目录或任何 JSON 记录文件打进 `.alfredworkflow`。

## Tinycast

该更新器也提供 [Tinycast 扩展](tinycast/README.md)，可在 Tinycast 内选择版本、查看更新说明及执行部署。
