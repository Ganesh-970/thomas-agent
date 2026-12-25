const vscode = require('vscode');
const http = require('http');

function postJson(baseUrl, path, body) {
  return new Promise((resolve, reject) => {
    const url = new URL(path, baseUrl);
    const data = JSON.stringify(body);
    const req = http.request(
      { hostname: url.hostname, port: url.port || 80, path: url.pathname, method: 'POST', headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) } },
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

function activate(context) {
  const cfg = () => vscode.workspace.getConfiguration('localagent');
  context.subscriptions.push(
    vscode.commands.registerCommand('localagent.openTui', () => {
      const exe = cfg().get('executable', 'localagent');
      const cwd = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || '';
      const term = vscode.window.createTerminal({ name: 'LocalAgent', cwd: cwd || undefined });
      term.show();
      term.sendText(cwd ? `& "${exe}" --cwd "${cwd}"` : `& "${exe}"`);
    }),
    vscode.commands.registerCommand('localagent.openWeb', () => {
      vscode.env.openExternal(vscode.Uri.parse(cfg().get('webUrl', 'http://127.0.0.1:8091')));
    }),
    vscode.commands.registerCommand('localagent.bench', () => {
      const term = vscode.window.createTerminal({ name: 'LocalAgent Bench' });
      term.show();
      term.sendText(`& "${cfg().get('executable', 'localagent')}" bench`);
    }),
    vscode.commands.registerCommand('localagent.askSelection', async () => {
      const editor = vscode.window.activeTextEditor;
      if (!editor) return vscode.window.showInformationMessage('Select code first.');
      const question = await vscode.window.showInputBox({ prompt: 'Ask LocalAgent about selection:' });
      if (!question) return;
      const webUrl = cfg().get('webUrl', 'http://127.0.0.1:8091');
      try {
        await postJson(webUrl, '/api/chat/send', {
          text: `${question}\n\nFile: ${editor.document.fileName}\n\`\`\`\n${editor.document.getText(editor.selection)}\n\`\`\``,
        });
        vscode.window.showInformationMessage('Sent to LocalAgent.');
      } catch {
        vscode.window.showErrorMessage(`Could not reach ${webUrl}. Run 'localagent web' first.`);
      }
    })
  );
}

module.exports = { activate, deactivate: () => {} };
