import argparse
import hashlib
import json
import ssl
import sys
from pathlib import Path

from functools import wraps
from flask import Flask, redirect, url_for, render_template_string, jsonify, request, session, send_from_directory

app = Flask(__name__)
app.secret_key = 'SERVIDORPBI_LOCAL_SECRET'

CONFIG_PATH = Path(__file__).with_name('SERVIDORPBI_CONFIG.json')
LOGO_FILENAMES = ['logo.png', 'logo.svg']

REPORT_HTML = '''
<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Relatório Power BI</title>
    <style>
      body,html{margin:0;padding:0;height:100%;background:#111;color:#fff;}
      iframe{border:0;outline:0;width:100%;height:100vh;display:block;}
    </style>
  </head>
  <body>
    <iframe src="{{ embed_url }}" allowfullscreen="true" sandbox="allow-same-origin allow-scripts allow-popups allow-forms allow-popups-to-escape-sandbox allow-top-navigation"></iframe>
  </body>
</html>
'''

MISSING_CONFIG_HTML = '''
<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Configuração necessária</title>
    <style>
      body { font-family: Arial, sans-serif; margin: 40px; }
      .card { max-width: 640px; margin: auto; padding: 24px; border: 1px solid #ddd; border-radius: 12px; background: #fafafa; }
      a { color: #0d6efd; text-decoration: none; }
    </style>
  </head>
  <body>
    <div class="card">
      <h1>Configuração local necessária</h1>
      <p>Não há configuração local gravada para o relatório Power BI.</p>
      <p>Execute o servidor com <code>python SERVIDORPBI.PY --configure</code> para abrir a interface local de configuração.</p>
    <p>Ou acesse <code>http://localhost:5000</code> depois de configurar.</p>
    </div>
  </body>
</html>
'''


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode('utf-8')).hexdigest()


def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        except Exception:
            return {}
    return {}


def save_config(data: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')


def config_ready(config: dict) -> bool:
    return bool(config.get('username') and config.get('password_hash') and config.get('embed_url'))


def prompt_credentials_on_startup() -> dict:
    """Pede credenciais de autenticação via console a cada inicialização."""
    print('\n' + '='*50)
    print('AUTENTICAÇÃO - SERVIDOR POWER BI')
    print('='*50 + '\n')
    
    username = input('Usuário para login: ').strip()
    while not username:
        print('⚠️  Usuário não pode ser vazio.')
        username = input('Usuário para login: ').strip()
    
    password = input('Senha para login: ').strip()
    while not password:
        print('⚠️  Senha não pode ser vazia.')
        password = input('Senha para login: ').strip()
    
    embed_url = input('Link do embed do Power BI (Publish to Web): ').strip()
    while not embed_url:
        print('⚠️  Link do embed não pode ser vazio.')
        embed_url = input('Link do embed do Power BI (Publish to Web): ').strip()
    
    if not (embed_url.startswith('http://') or embed_url.startswith('https://')):
        print('⚠️  O link deve começar com http:// ou https://')
        return prompt_credentials_on_startup()
    
    print('\n✓ Autenticação configurada com sucesso!')
    print('='*50 + '\n')
    
    return {
        'username': username,
        'password_hash': hash_password(password),
        'embed_url': embed_url
    }



@app.route('/', methods=['GET'])
def root():
    config = load_config()
    if not config_ready(config):
        return render_template_string(MISSING_CONFIG_HTML)
    return redirect(url_for('login'))


LOGIN_HTML = '''
<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Login Power BI</title>
    <style>
      body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center; font-family: Arial, sans-serif; background: #000; color: #eee; }
      .card { width: min(100%, 420px); padding: 32px; background: #111; border: 1px solid #222; border-radius: 20px; box-shadow: 0 16px 50px rgba(0,0,0,0.45); }
      .logo { display: block; margin: 0 auto 16px auto; max-width: 180px; max-height: 180px; width: auto; height: auto; }
      h1 { margin: 0 0 18px; font-size: 28px; text-align: center; color: #fff; }
      label { display: block; margin-top: 16px; color: #bbb; }
      input { width: 100%; padding: 12px 14px; margin-top: 8px; border: 1px solid #333; border-radius: 12px; background: #111; color: #fff; }
      input::placeholder { color: #777; }
      button { width: 100%; margin-top: 24px; padding: 14px; border: none; border-radius: 14px; background: #1b6ef5; color: #fff; font-size: 16px; cursor: pointer; }
      button:hover { background: #3d7ef7; }
      .error { margin-top: 18px; color: #ff6f6f; text-align: center; }
    </style>
  </head>
  <body>
    <div class="card">
      {% if logo_exists %}
      <img src="{{ logo_url }}" alt="Logo" class="logo">
      {% endif %}
      <h1>Login</h1>
      <form method="post">
        <label>Usuário local</label>
        <input type="text" name="username" value="{{ username }}" required>
        <label>Senha local</label>
        <input type="password" name="password" required>
        <button type="submit">Entrar</button>
      </form>
      {% if error %}
      <div class="error">{{ error }}</div>
      {% endif %}
    </div>
  </body>
</html>
'''


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get('logged_in'):
            return view(*args, **kwargs)
        return redirect(url_for('login', next=request.path))
    return wrapped


def get_logo_path():
    for filename in LOGO_FILENAMES:
        path = CONFIG_PATH.parent / filename
        if path.exists():
            return path
    return None


@app.route('/logo')
def logo():
    logo_path = get_logo_path()
    if logo_path:
        return send_from_directory(CONFIG_PATH.parent, logo_path.name)
    return ('', 404)


@app.route('/login', methods=['GET', 'POST'])
def login():
    config = load_config()
    if not config_ready(config):
        return render_template_string(MISSING_CONFIG_HTML)

    error = ''
    logo_path = get_logo_path()
    logo_exists = logo_path is not None
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if username == config.get('username') and hash_password(password) == config.get('password_hash'):
            session['logged_in'] = True
            return redirect(url_for('report'))
        error = 'Usuário ou senha inválidos.'

    return render_template_string(
        LOGIN_HTML,
        error=error,
        username=config.get('username', ''),
        logo_exists=logo_exists,
        logo_url=url_for('logo') if logo_exists else ''
    )


@app.route('/logout', methods=['GET'])
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/report', methods=['GET'])
@login_required
def report():
    config = load_config()
    return render_template_string(REPORT_HTML, embed_url=config['embed_url'])


@app.route('/api/credentials', methods=['GET'])
def get_credentials():
    config = load_config()
    if not config_ready(config):
        return jsonify({'error': 'Configuração não encontrada'}), 404
    return jsonify({
        'embed_url': config.get('embed_url', '')
    })


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Servidor Power BI local com autenticação por console')
    parser.add_argument('--https', action='store_true', help='Executar o servidor em HTTPS usando certificado local')
    parser.add_argument('--cert', default='cert.pem', help='Caminho para o certificado SSL (PEM)')
    parser.add_argument('--key', default='key.pem', help='Caminho para a chave SSL (PEM)')
    args = parser.parse_args()

    try:
        # Sempre solicita credenciais ao iniciar
        current_config = prompt_credentials_on_startup()
        save_config(current_config)
    except KeyboardInterrupt:
        print('\n\n❌ Inicialização cancelada pelo usuário.')
        sys.exit(1)
    except Exception as e:
        print(f'\n❌ Erro durante a configuração: {e}')
        sys.exit(1)

    ssl_context = None
    if args.https:
        cert_path = Path(args.cert)
        key_path = Path(args.key)
        if not cert_path.exists() or not key_path.exists():
            print('❌ Certificado SSL não encontrado.')
            print(f'Gere arquivos válidos e confiáveis em {cert_path} e {key_path}.')
            print('\nExemplo com mkcert:')
            print('  mkcert -key-file key.pem -cert-file cert.pem 10.1.5.54 localhost 127.0.0.1')
            sys.exit(1)
        ssl_context = (str(cert_path), str(key_path))
        print(f'🔒 Servindo em HTTPS usando {cert_path} e {key_path}')
    else:
        print('⚠️  Servidor em HTTP (sem SSL)')
    
    print(f'🌐 Servidor iniciando em http{"s" if args.https else ""}://0.0.0.0:5000\n')
    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False, ssl_context=ssl_context)
