const vscode = require('vscode');
const http = require('http');

function postJson(baseUrl, path, body) {
  return new Promise((resolve, reject) => {
    const url = new URL(path, baseUrl);
    const data = JSON.stringify(body);
    const req = http.request(
      {
        hostname: url.hostname,
        port: url.port || 80,
        path: url.pathname,
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) },
      },
      (res) => {
        let buf = '';
        res.on('data', (c) => (buf += c));
        res.on('end', () => resolve({ status: res.statusCode, body: buf }));
      }
    );
    req.on('error', reject);
    req.write(data);
    req.end();
  });
}

function sendPrompt(webUrl, text) {
  return postJson(webUrl, '/api/chat/send', { text });
}

function activate(context) {
  const cfg = () => vscode.workspace.getConfiguration('localagent');
  const getWebUrl = () => cfg().get('webUrl', 'http://127.0.0.1:8091');

  async function withSelection(instructionPrefix, requirePrompt) {
    const editor = vscode.window.activeTextEditor;
    if (!editor) return vscode.window.showInformationMessage('Open a file and select code first.');
    const sel = editor.document.getText(editor.selection) || editor.document.getText();
    if (!sel.trim()) return vscode.window.showInformationMessage('No code selected.');
    let prompt = instructionPrefix;
    if (requirePrompt) {
      const q = await vscode.window.showInputBox({ prompt: 'Ask Thomas Agent about selection:' });
      if (!q) return;
      prompt = q;
    }
    const webUrl = getWebUrl();
    try {
      await sendPrompt(webUrl, `${prompt}\n\nFile: ${editor.document.fileName}\n\`\`\`\n${sel.slice(0, 12000)}\n\`\`\``);
      vscode.window.showInformationMessage('Sent to Thomas Agent.');
    } catch {
      vscode.window.showErrorMessage(`Could not reach ${webUrl}. Run 'thomas-agent web' first.`);
    }
  }

  context.subscriptions.push(
    vscode.commands.registerCommand('localagent.openTui', () => {
      const exe = cfg().get('executable', 'thomas-agent');
      const cwd = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || '';
      const term = vscode.window.createTerminal({ name: 'Thomas Agent', cwd: cwd || undefined });
      term.show();
      term.sendText(cwd ? `& "${exe}" --cwd "${cwd}"` : `& "${exe}"`);
    }),
    vscode.commands.registerCommand('localagent.openWeb', () => {
      vscode.env.openExternal(vscode.Uri.parse(getWebUrl()));
    }),
    vscode.commands.registerCommand('localagent.bench', () => {
      const term = vscode.window.createTerminal({ name: 'Thomas Agent Bench' });
      term.show();
      term.sendText(`& "${cfg().get('executable', 'thomas-agent')}" bench`);
    }),
    vscode.commands.registerCommand('localagent.askSelection', () => withSelection('', true)),
    vscode.commands.registerCommand('localagent.explainSelection', () => withSelection('Explain this code clearly, including edge cases and complexity:', false)),
    vscode.commands.registerCommand('localagent.generateTests', () => withSelection('Generate clean pytest/unit tests covering happy paths and edge cases for this code:', false)),
    vscode.commands.registerCommand('localagent.refactorSelection', () => withSelection('Refactor this code for clarity, modularity, and safety without changing behavior:', false)),
    vscode.commands.registerCommand('localagent.diagnoseError', async () => {
      const editor = vscode.window.activeTextEditor;
      if (!editor) return vscode.window.showInformationMessage('Open a file first.');
      const diags = vscode.languages.getDiagnostics(editor.document.uri);
      const summary = diags.slice(0, 15).map((d) => `Line ${d.range.start.line + 1}: ${d.message}`).join('\n') || 'No editor diagnostics reported.';
      try {
        await sendPrompt(getWebUrl(), `Diagnose and suggest fixes for ${editor.document.fileName}:\n${summary}`);
        vscode.window.showInformationMessage('Sent diagnostics to Thomas Agent.');
      } catch {
        vscode.window.showErrorMessage(`Could not reach ${getWebUrl}. Run 'thomas-agent web' first.`);
      }
    }),
    vscode.commands.registerCommand('localagent.projectChat', async () => {
      const q = await vscode.window.showInputBox({ prompt: 'Ask Thomas Agent about this project:' });
      if (!q) return;
      const root = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || '';
      try {
        await sendPrompt(getWebUrl(), `[Project: ${root}]\n${q}`);
        vscode.window.showInformationMessage('Sent project question to Thomas Agent.');
      } catch {
        vscode.window.showErrorMessage(`Could not reach ${getWebUrl}. Run 'thomas-agent web' first.`);
      }
    })
  );
}

module.exports = { activate, deactivate: () => {} };
