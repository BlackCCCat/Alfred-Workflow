import React, { useEffect, useState } from "react";
import { Action, ActionPanel, Detail, List, confirmAlert, environment, getPreferenceValues, useNavigation } from "@raycast/api";
import { spawn } from "node:child_process";
import { accessSync, constants } from "node:fs";
import { join } from "node:path";

const components = [
  ["scheme", "万象方案"],
  ["dict", "万象词库"],
  ["model", "万象语法模型"],
];

function pythonPath(configured) {
  for (const path of [configured?.trim() || "/opt/homebrew/bin/python3", "/usr/local/bin/python3"]) {
    try {
      accessSync(path, constants.X_OK);
      return path;
    } catch (error) {
      if (configured?.trim()) throw error;
    }
  }
  throw new Error("找不到 Python 3。请安装 Python 3，或在扩展设置填写其完整路径。");
}

function runUpdater(args, onLog = () => {}) {
  return new Promise((resolve, reject) => {
    const { python_path, ...preferences } = getPreferenceValues();
    const env = { ...process.env };
    for (const [key, value] of Object.entries(preferences)) {
      if (typeof value === "string") env[key] = value;
    }

    const bridge = join(environment.assetsPath, "backend", "bridge.py");
    const child = spawn(pythonPath(python_path), ["-B", bridge, environment.supportPath, ...args], { env });
    let buffer = "";
    let stderr = "";
    let result;
    child.stdout.setEncoding("utf8");
    child.stdout.on("data", (chunk) => {
      buffer += chunk;
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        try {
          const event = JSON.parse(line);
          if (event.log) onLog(event.log);
          else result = event;
        } catch (error) {
          reject(error);
        }
      }
    });
    child.stderr.setEncoding("utf8");
    child.stderr.on("data", (chunk) => { stderr += chunk; });
    child.on("error", reject);
    child.on("close", (code) => {
      if (code === 0 && result) resolve(result);
      else reject(new Error(result?.error || stderr.trim() || `更新器退出（${code}）`));
    });
  });
}

function Operation({ args, title }) {
  const [logs, setLogs] = useState([]);
  const [outcome, setOutcome] = useState();
  useEffect(() => {
    runUpdater(args, (line) => setLogs((previous) => [...previous.slice(-39), line]))
      .then(setOutcome)
      .catch((error) => setOutcome({ error: error.message }));
  }, []);

  const output = outcome?.error ? [`**失败** · ${outcome.error}`] : outcome?.messages ?? logs;
  const logView = <Detail navigationTitle="运行日志" markdown={logs.join("  \n")} />;
  const redeploy = outcome?.messages && components.some(([key]) => key === args[0])
    ? "单项更新完成后，可返回主菜单重新部署 Rime。"
    : "";
  return (
    <Detail
      navigationTitle={title}
      isLoading={!outcome}
      markdown={[output.join("  \n") || "正在运行…", redeploy, outcome?.notes].filter(Boolean).join("\n\n")}
      actions={outcome && logs.length > 0 ? <ActionPanel>
        <Action.Push title="查看运行日志" target={logView} />
      </ActionPanel> : undefined}
    />
  );
}

function LocalVersions() {
  const [result, setResult] = useState();
  useEffect(() => {
    runUpdater(["status"])
      .then(setResult)
      .catch((error) => setResult({ error: error.message }));
  }, []);

  const status = result?.status;
  return <List navigationTitle="当前版本" isLoading={!result} filtering={false}>
    {result?.error && <List.EmptyView title="无法读取本地版本" description={result.error} />}
    {status && <>
      <List.Section title={`${status.scheme} · ${status.engine} · ${status.source}`}>
        {components.map(([key, label]) => {
          const record = status.records[key];
          return <List.Item key={key} title={label} subtitle={record.tag || "暂无记录"}
            accessories={record.updated_at ? [{ text: record.updated_at.slice(0, 10) }] : []}
            actions={<ActionPanel>
              <Action.Push title="查看可用版本" target={<Versions component={key} label={label} />} />
            </ActionPanel>}
          />;
        })}
      </List.Section>
      <List.Section title="配置">
        <List.Item title="Rime 用户目录" subtitle={status.directory}
          actions={<ActionPanel>
            <Action.CopyToClipboard title="复制目录路径" content={status.directory} />
          </ActionPanel>}
        />
      </List.Section>
    </>}
  </List>;
}

function RunAction({ args, title, start }) {
  return <Action title={title} onAction={async () => {
    if (await confirmAlert({ title, message: "将操作当前扩展设置所指定的 Rime 用户目录。" })) {
      start(<Operation args={args} title={title} />);
    }
  }} />;
}

function Versions({ component, label }) {
  const [result, setResult] = useState();
  useEffect(() => {
    runUpdater(["versions", component])
      .then(setResult)
      .catch((error) => setResult({ error: error.message }));
  }, []);
  if (result?.error) return <Detail navigationTitle={label} markdown={result.error} />;

  return (
    <List navigationTitle={label} isLoading={!result} searchBarPlaceholder="搜索版本">
      {result && !result.assets.length && <List.EmptyView title="未找到匹配版本" />}
      {result?.assets.map((asset) => (
        <List.Item
          key={`${asset.tag}/${asset.name}`}
          title={asset.tag}
          subtitle={asset.name}
          accessories={[{ text: asset.date }]}
          actions={<ActionPanel><Action.Push title="查看并更新" target={
            <Release component={component} label={label} asset={asset} />
          } /></ActionPanel>}
        />
      ))}
    </List>
  );
}

function Release({ component, label, asset }) {
  const { push } = useNavigation();
  return <Detail
    navigationTitle={asset.tag}
    markdown={`# ${asset.tag}\n\n${asset.name}\n\n${asset.notes || "没有更新说明。"}`}
    actions={<ActionPanel>
      <RunAction args={[component, asset.tag, asset.name]} title={`更新${label}`} start={push} />
    </ActionPanel>}
  />;
}

export default function Wanxiang() {
  const { push } = useNavigation();
  return <List navigationTitle="万象 Rime 更新">
    <List.Item title="查看当前版本" actions={<ActionPanel>
      <Action.Push title="查看当前版本" target={<LocalVersions />} />
    </ActionPanel>} />
    <List.Item title="更新全部并部署" actions={<ActionPanel>
      <RunAction args={["all"]} title="更新全部并部署" start={push} />
    </ActionPanel>} />
    {components.map(([component, label]) => <List.Item key={component} title={label} subtitle="选择版本"
      actions={<ActionPanel><Action.Push title="查看可用版本" target={<Versions component={component} label={label} />} /></ActionPanel>}
    />)}
    <List.Item title="重新部署 Rime" actions={<ActionPanel>
      <RunAction args={["deploy"]} title="重新部署 Rime" start={push} />
    </ActionPanel>} />
  </List>;
}
