# 万象 Rime 更新 · Tinycast

在 Tinycast 的扩展列表中打开「万象 Rime 更新」。可以查看本地版本、浏览可用版本和更新说明、更新单个组件、更新全部并自动部署，或只重新部署。扩展用 Tinycast 的内置列表和详情视图，复用此仓库的 Python 更新和部署逻辑。

## 构建与安装

需要 Node.js 18+ 和 Python 3.10+。本地构建时，从仓库根目录运行：

```sh
cd rime-updater/tinycast
npm ci
npm run build
```

在 Tinycast 中启用扩展，然后在「设置 → 扩展 → 安装 → 从文件夹添加」中选择生成的 `dist`。在扩展设置中选好输入法引擎、万象方案和下载源。Python 默认从 Homebrew 和 `/usr/local/bin` 查找，也可以填写完整路径。

如已在 Alfred 使用本工具，请填入相同的引擎、方案和下载源。若此前自定义了 Rime 用户目录或排除清单，也请填入相同路径。扩展会读取 Rime 用户目录已有的更新记录，其下载缓存和文件清单存放在 Tinycast 的扩展数据目录。请避免在两个启动器中同时更新同一 Rime 目录。

先用「查看当前版本」确认目录与版本，再进行实际更新。
