from fastapi import FastAPI, Request, HTTPException
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from fastapi import File, UploadFile
from starlette.middleware.sessions import SessionMiddleware
import mysql.connector
import os
from pathlib import Path
from uuid import uuid4

def carregar_variaveis_env(caminho):
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip("\"'"))

carregar_variaveis_env(Path(__file__).resolve().parent / ".env")

variaveis_obrigatorias = ("SECRET_KEY", "MYSQL_HOST", "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_DATABASE")
variaveis_ausentes = [nome for nome in variaveis_obrigatorias if not os.getenv(nome)]
if variaveis_ausentes:
    raise RuntimeError(
        "Configure as variáveis no arquivo .env ou no ambiente: "
        + ", ".join(variaveis_ausentes)
    )

conexao = mysql.connector.connect(
    host=os.environ["MYSQL_HOST"],
    user=os.environ["MYSQL_USER"],
    password=os.environ["MYSQL_PASSWORD"],
    database=os.environ["MYSQL_DATABASE"],
    port=int(os.getenv("MYSQL_PORT", "3306")),
)
cursor = conexao.cursor()
cursor.execute(
    "CREATE TABLE IF NOT EXISTS fotos_perfil ("
    "usuario_id INT NOT NULL PRIMARY KEY, "
    "nome_arquivo VARCHAR(255) NOT NULL"
    ") ENGINE=InnoDB"
)
cursor.execute(
    "CREATE TABLE IF NOT EXISTS curtidas_posts ("
    "usuario_id INT NOT NULL, "
    "post_id INT NOT NULL, "
    "PRIMARY KEY (usuario_id, post_id)"
    ") ENGINE=InnoDB"
)
app = FastAPI()
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SECRET_KEY"],
)
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")

def preparar_comentarios(comentarios, usuario, pode_moderar=False):
    resultado = []
    for indice, linha in enumerate((comentarios or "").splitlines()):
        autor, separador, _ = linha.partition(": ")
        resultado.append({
            "texto": linha,
            "indice": indice,
            "pode_excluir": bool(usuario) and (pode_moderar or (separador and autor == usuario)),
        })
    return resultado

def excluir_comentario(post_id, comentario_id, usuario, usuario_id):
    cursor.execute("SELECT comentarios, usuario_id FROM posts WHERE id_posts = %s", (post_id,))
    post = cursor.fetchone()
    if not post:
        return
    linhas = (post[0] or "").splitlines()
    if comentario_id < 0 or comentario_id >= len(linhas):
        return
    autor, separador, _ = linhas[comentario_id].partition(": ")
    pode_excluir = post[1] == usuario_id or (separador and autor == usuario)
    if pode_excluir:
        linhas.pop(comentario_id)
        cursor.execute(
            "UPDATE posts SET comentarios = %s WHERE id_posts = %s",
            ("\n".join(linhas) or None, post_id),
        )
        conexao.commit()

@app.api_route("/", methods=["GET", "POST"])

async def home(request: Request):
    esta_logado = bool(request.session.get("id"))
    usuario_id = request.session.get("id")
    nome_pesquisa = (request.query_params.get("nome") or "").strip()
    resultados_pesquisa = []
    posts_seguindo = []
    if esta_logado and nome_pesquisa:
        cursor.execute(
            "SELECT usuarios.nome, fotos_perfil.nome_arquivo FROM usuarios "
            "LEFT JOIN fotos_perfil ON fotos_perfil.usuario_id = usuarios.id "
            "WHERE usuarios.nome LIKE %s ORDER BY usuarios.nome LIMIT 20",
            (f"%{nome_pesquisa}%",),
        )
        for nome, arquivo_foto in cursor.fetchall():
            resultados_pesquisa.append({
                "nome": nome,
                "foto": f"/static/{nome}/{arquivo_foto}" if arquivo_foto else None,
            })
    if esta_logado:
        cursor.execute(
            "SELECT posts.id_posts, usuarios.nome, posts.nome_arquivo, posts.curtidas, posts.comentarios, fotos_perfil.nome_arquivo, "
            "posts.usuario_id, "
            "EXISTS(SELECT 1 FROM curtidas_posts WHERE post_id = posts.id_posts AND usuario_id = %s) "
            "FROM posts JOIN usuarios ON usuarios.id = posts.usuario_id "
            "LEFT JOIN fotos_perfil ON fotos_perfil.usuario_id = usuarios.id "
            "WHERE posts.usuario_id = %s "
            "OR posts.usuario_id IN ("
            "SELECT seguido_id FROM relacionamentos WHERE seguidor_id = %s) "
            "ORDER BY posts.id_posts DESC LIMIT 50",
            (usuario_id, usuario_id, usuario_id),
        )
        for post_id, autor, nome_arquivo, curtidas, comentarios, arquivo_foto, autor_id, curtido in cursor.fetchall():
            posts_seguindo.append({
                "id": post_id,
                "autor": autor,
                "imagem": f"/static/{autor}/{nome_arquivo}",
                "curtidas": curtidas,
                "comentarios": preparar_comentarios(
                    comentarios,
                    request.session.get("usuario"),
                    pode_moderar=autor_id == usuario_id,
                ),
                "foto_perfil": f"/static/{autor}/{arquivo_foto}" if arquivo_foto else None,
                "curtido": bool(curtido),
            })
    return templates.TemplateResponse(
    request=request,
    name="index.html",
        context={
            "titulo": "Página inicial",
            "nome_pesquisa": nome_pesquisa,
            "resultados_pesquisa": resultados_pesquisa,
            "esta_logado": esta_logado,
            "posts_seguindo": posts_seguindo,
        },
    )

@app.post("/feed/acao", name="acao_feed")
async def acao_feed(request: Request):
    usuario = request.session.get("usuario")
    if not request.session.get("id"):
        return RedirectResponse(url=request.url_for("login"), status_code=303)

    formulario = await request.form()
    acao = formulario.get("acao")
    post_id = formulario.get("post_id")
    if post_id and post_id.isdigit():
        post_id = int(post_id)
        if acao == "curtir":
            cursor.execute(
                "INSERT IGNORE INTO curtidas_posts (usuario_id, post_id) VALUES (%s, %s)",
                (request.session["id"], post_id),
            )
            if cursor.rowcount:
                cursor.execute("UPDATE posts SET curtidas = curtidas + 1 WHERE id_posts = %s", (post_id,))
            conexao.commit()
        elif acao == "tirar_curtida":
            cursor.execute(
                "DELETE FROM curtidas_posts WHERE usuario_id = %s AND post_id = %s",
                (request.session["id"], post_id),
            )
            if cursor.rowcount:
                cursor.execute(
                    "UPDATE posts SET curtidas = GREATEST(COALESCE(curtidas, 0) - 1, 0) WHERE id_posts = %s",
                    (post_id,),
                )
            conexao.commit()
        elif acao == "comentar":
            comentario = (formulario.get("comentario") or "").strip()
            if comentario:
                cursor.execute("SELECT comentarios FROM posts WHERE id_posts = %s", (post_id,))
                post = cursor.fetchone()
                if post:
                    comentario = comentario.replace("\r", " ").replace("\n", " ")
                    novo_comentario = f"{usuario}: {comentario}"
                    comentarios = post[0] or ""
                    comentarios = f"{comentarios}\n{novo_comentario}" if comentarios else novo_comentario
                    cursor.execute(
                        "UPDATE posts SET comentarios = %s WHERE id_posts = %s",
                        (comentarios, post_id),
                    )
                    conexao.commit()
        elif acao == "excluir_comentario":
            comentario_id = formulario.get("comentario_id")
            if comentario_id and comentario_id.isdigit():
                excluir_comentario(post_id, int(comentario_id), usuario, request.session["id"])
    return RedirectResponse(url=request.url_for("home"), status_code=303)

@app.get("/usuario/{nome}", name="usuario")
async def pagina_usuario(request: Request, nome: str):
    cursor.execute("SELECT id, nome FROM usuarios WHERE nome = %s", (nome,))
    usuario_encontrado = cursor.fetchone()
    if not usuario_encontrado:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    usuario_id, nome_usuario = usuario_encontrado
    cursor.execute("SELECT nome_arquivo FROM fotos_perfil WHERE usuario_id = %s", (usuario_id,))
    foto_encontrada = cursor.fetchone()
    foto_perfil = f"/static/{nome_usuario}/{foto_encontrada[0]}" if foto_encontrada else None
    cursor.execute("SELECT COUNT(*) FROM relacionamentos WHERE seguido_id = %s", (usuario_id,))
    resultado_seguidores = cursor.fetchone()
    cursor.execute("SELECT COUNT(*) FROM relacionamentos WHERE seguidor_id = %s", (usuario_id,))
    resultado_seguindo = cursor.fetchone()
    esta_seguindo = False
    seguidor_id = request.session.get("id")
    if seguidor_id and seguidor_id != usuario_id:
        cursor.execute(
            "SELECT 1 FROM relacionamentos WHERE seguidor_id = %s AND seguido_id = %s",
            (seguidor_id, usuario_id),
        )
        esta_seguindo = cursor.fetchone() is not None
    cursor.execute(
        "SELECT posts.id_posts, usuarios.nome, posts.nome_arquivo, posts.curtidas, posts.comentarios, "
        "EXISTS(SELECT 1 FROM curtidas_posts WHERE post_id = posts.id_posts AND usuario_id = %s) "
        "FROM posts JOIN usuarios ON usuarios.id = posts.usuario_id "
        "WHERE usuarios.id = %s ORDER BY posts.id_posts DESC",
        (request.session.get("id"), usuario_id),
    )
    posts = []
    for post_id, autor, nome_arquivo, curtidas, comentarios, curtido in cursor.fetchall():
        posts.append({
            "id": post_id,
            "autor": autor,
            "imagem": f"/static/{autor}/{nome_arquivo}",
            "curtidas": curtidas,
            "comentarios": preparar_comentarios(
                comentarios,
                request.session.get("usuario"),
                pode_moderar=request.session.get("id") == usuario_id,
            ),
            "curtido": bool(curtido),
        })
    return templates.TemplateResponse(
        request=request,
        name="perfil.html",
        context={
            "posts": posts,
            "nome_user": nome_usuario,
            "seguidores": resultado_seguidores[0],
            "seguindo": resultado_seguindo[0],
            "is_owner": request.session.get("id") == usuario_id,
            "esta_logado": bool(request.session.get("id")),
            "esta_seguindo": esta_seguindo,
            "foto_perfil": foto_perfil,
        },
    )

@app.get("/usuario/{nome}/relacoes", name="relacoes_usuario")
async def relacoes_usuario(request: Request, nome: str):
    cursor.execute("SELECT id, nome FROM usuarios WHERE nome = %s", (nome,))
    usuario = cursor.fetchone()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    usuario_id, nome_usuario = usuario

    cursor.execute(
        "SELECT usuarios.nome, fotos_perfil.nome_arquivo FROM relacionamentos "
        "JOIN usuarios ON usuarios.id = relacionamentos.seguidor_id "
        "LEFT JOIN fotos_perfil ON fotos_perfil.usuario_id = usuarios.id "
        "WHERE relacionamentos.seguido_id = %s ORDER BY usuarios.nome",
        (usuario_id,),
    )
    seguidores = [
        {"nome": nome, "foto": f"/static/{nome}/{arquivo_foto}" if arquivo_foto else None}
        for nome, arquivo_foto in cursor.fetchall()
    ]
    cursor.execute(
        "SELECT usuarios.nome, fotos_perfil.nome_arquivo FROM relacionamentos "
        "JOIN usuarios ON usuarios.id = relacionamentos.seguido_id "
        "LEFT JOIN fotos_perfil ON fotos_perfil.usuario_id = usuarios.id "
        "WHERE relacionamentos.seguidor_id = %s ORDER BY usuarios.nome",
        (usuario_id,),
    )
    seguindo = [
        {"nome": nome, "foto": f"/static/{nome}/{arquivo_foto}" if arquivo_foto else None}
        for nome, arquivo_foto in cursor.fetchall()
    ]
    return templates.TemplateResponse(
        request=request,
        name="relacionamentos.html",
        context={
            "nome_user": nome_usuario,
            "seguidores": seguidores,
            "seguindo": seguindo,
            "esta_logado": bool(request.session.get("id")),
        },
    )

@app.post("/usuario/{nome}/seguir", name="seguir_usuario")
async def seguir_usuario(request: Request, nome: str):
    seguidor_id = request.session.get("id")
    if not seguidor_id:
        return RedirectResponse(url=request.url_for("login"), status_code=303)

    cursor.execute("SELECT id FROM usuarios WHERE nome = %s", (nome,))
    usuario_encontrado = cursor.fetchone()
    if not usuario_encontrado:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    seguido_id = usuario_encontrado[0]
    if seguidor_id != seguido_id:
        formulario = await request.form()
        acao = formulario.get("acao")
        if acao == "seguir":
            cursor.execute(
                "INSERT IGNORE INTO relacionamentos (seguidor_id, seguido_id) VALUES (%s, %s)",
                (seguidor_id, seguido_id),
            )
        elif acao == "deixar_de_seguir":
            cursor.execute(
                "DELETE FROM relacionamentos WHERE seguidor_id = %s AND seguido_id = %s",
                (seguidor_id, seguido_id),
            )
        conexao.commit()
    return RedirectResponse(url=request.url_for("usuario", nome=nome), status_code=303)

@app.get("/logout", name="logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url=request.url_for("home"), status_code=303)

@app.api_route("/cadastro", methods=["GET", "POST"])
async def cadastra(request: Request):
    nome = None
    senha = None
    mensagem = None
    if request.method == "POST":
        formulario = await request.form()
        nome = formulario.get("nome")
        senha = formulario.get("senha")
        cursor.execute("SELECT * FROM usuarios WHERE nome = %s", (nome,))
        revisao_cadastro = cursor.fetchone()
        if revisao_cadastro:
            mensagem = "Nome já existente"
        else:
            cursor.execute("INSERT INTO usuarios (nome, senha) VALUES (%s, %s)", (nome, senha),)
            conexao.commit()
            os.mkdir(f"static/{nome}")    
    return templates.TemplateResponse(
        request=request,
        name="cadastro.html",
            context={
                "nome": nome,
                "senha": senha,
                "mensagem": mensagem
            },
    )
@app.api_route("/login", methods=["GET", "POST"])
async def login(request: Request):
    nome_loga = None
    senha_loga = None
    mensagem_loga = None
    if request.method == "POST":
        formulario = await request.form()
        nome_loga = formulario.get("nome_loga")
        senha_loga = formulario.get("senha_loga")
        cursor.execute("SELECT id FROM usuarios WHERE nome = %s AND senha = %s", (nome_loga, senha_loga))
        verificacao_loga = cursor.fetchone()
        if verificacao_loga:
            request.session["usuario"] = nome_loga
            request.session["id"] = verificacao_loga[0]
            return RedirectResponse(url=request.url_for("perfil"), status_code=303)
        else:
            mensagem_loga = "Conta não encontrada"
    return templates.TemplateResponse(
        request=request,
        name="login.html",
            context={
                "nome_loga": nome_loga,
                "senha_loga": senha_loga,
                "mensagem_loga": mensagem_loga
            },
    )
@app.api_route("/perfil", methods=["GET", "POST"])
async def perfil(request: Request, arquivo: UploadFile | None = File(None)):
    usuario = request.session.get("usuario")
    usuario_id = request.session.get("id")
    if not usuario_id:
        return RedirectResponse(url=request.url_for("login"), status_code=303)

    pasta = f"static/{usuario}"
    os.makedirs(pasta, exist_ok=True)
    if request.method == "POST":
        formulario = await request.form()
        acao = formulario.get("acao")

        if acao == "curtir":
            post_id = formulario.get("post_id")
            if post_id and post_id.isdigit():
                post_id = int(post_id)
                cursor.execute(
                    "INSERT IGNORE INTO curtidas_posts (usuario_id, post_id) VALUES (%s, %s)",
                    (usuario_id, post_id),
                )
                if cursor.rowcount:
                    cursor.execute(
                        "UPDATE posts SET curtidas = curtidas + 1 WHERE id_posts = %s",
                        (post_id,),
                    )
                conexao.commit()
        elif acao == "tirar_curtida":
            post_id = formulario.get("post_id")
            if post_id and post_id.isdigit():
                post_id = int(post_id)
                cursor.execute(
                    "DELETE FROM curtidas_posts WHERE usuario_id = %s AND post_id = %s",
                    (usuario_id, post_id),
                )
                if cursor.rowcount:
                    cursor.execute(
                        "UPDATE posts SET curtidas = GREATEST(COALESCE(curtidas, 0) - 1, 0) WHERE id_posts = %s",
                        (post_id,),
                    )
                conexao.commit()
        elif acao == "comentar":
            post_id = formulario.get("post_id")
            comentario = (formulario.get("comentario") or "").strip()
            if post_id and post_id.isdigit() and comentario:
                cursor.execute(
                    "SELECT comentarios FROM posts WHERE id_posts = %s",
                    (int(post_id),),
                )
                post = cursor.fetchone()
                if post:
                    comentarios = post[0] or ""
                    comentario = comentario.replace("\r", " ").replace("\n", " ")
                    novo_comentario = f"{usuario}: {comentario}"
                    comentarios = f"{comentarios}\n{novo_comentario}" if comentarios else novo_comentario
                    cursor.execute(
                        "UPDATE posts SET comentarios = %s WHERE id_posts = %s",
                        (comentarios, int(post_id)),
                    )
                    conexao.commit()
        elif acao == "excluir_comentario":
            post_id = formulario.get("post_id")
            comentario_id = formulario.get("comentario_id")
            if post_id and post_id.isdigit() and comentario_id and comentario_id.isdigit():
                excluir_comentario(int(post_id), int(comentario_id), usuario, usuario_id)
        elif arquivo and arquivo.filename:
            extensao = Path(arquivo.filename).suffix.lower()
            if extensao in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
                nome_arquivo = f"{uuid4().hex}{extensao}"
                conteudo = await arquivo.read()
                if conteudo:
                    with open(os.path.join(pasta, nome_arquivo), "wb") as destino:
                        destino.write(conteudo)
                    cursor.execute(
                        "INSERT INTO posts (usuario_id, nome_arquivo, comentarios) VALUES (%s, %s, %s)",
                        (usuario_id, nome_arquivo, None),
                    )
                    conexao.commit()
        return RedirectResponse(url=request.url_for("perfil"), status_code=303)

    cursor.execute("SELECT COUNT(*) FROM relacionamentos WHERE seguido_id = %s", (usuario_id,))
    resultado_seguidores = cursor.fetchone()
    cursor.execute("SELECT COUNT(*) FROM relacionamentos WHERE seguidor_id = %s", (usuario_id,))
    resultado_seguindo = cursor.fetchone()
    cursor.execute("SELECT nome_arquivo FROM fotos_perfil WHERE usuario_id = %s", (usuario_id,))
    foto_encontrada = cursor.fetchone()
    foto_perfil = f"/static/{usuario}/{foto_encontrada[0]}" if foto_encontrada else None
    cursor.execute(
        "SELECT posts.id_posts, usuarios.nome, posts.nome_arquivo, posts.curtidas, posts.comentarios, "
        "EXISTS(SELECT 1 FROM curtidas_posts WHERE post_id = posts.id_posts AND usuario_id = %s) "
        "FROM posts JOIN usuarios ON usuarios.id = posts.usuario_id "
        "WHERE posts.usuario_id = %s ORDER BY posts.id_posts DESC",
        (usuario_id, usuario_id),
    )
    posts = []
    for post_id, autor, nome_arquivo, curtidas, comentarios, curtido in cursor.fetchall():
        posts.append({
            "id": post_id,
            "autor": autor,
            "imagem": f"/static/{autor}/{nome_arquivo}",
            "curtidas": curtidas,
            "comentarios": preparar_comentarios(comentarios, usuario, pode_moderar=True),
            "curtido": bool(curtido),
        })
    return templates.TemplateResponse(
        request=request,
        name="perfil.html",
            context={
                "arquivos": [post["imagem"] for post in posts],
                "posts": posts,
                "nome_user": usuario,
                "seguidores": resultado_seguidores[0],
                "seguindo": resultado_seguindo[0],
                "is_owner": True,
                "esta_logado": True,
                "esta_seguindo": False,
                "foto_perfil": foto_perfil,
            },
    )

@app.post("/perfil/foto", name="alterar_foto_perfil")
async def alterar_foto_perfil(request: Request, foto_perfil: UploadFile = File(...)):
    usuario = request.session.get("usuario")
    usuario_id = request.session.get("id")
    if not usuario_id:
        return RedirectResponse(url=request.url_for("login"), status_code=303)

    extensao = Path(foto_perfil.filename or "").suffix.lower()
    if extensao not in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
        return RedirectResponse(url=request.url_for("perfil"), status_code=303)

    conteudo = await foto_perfil.read()
    if conteudo:
        nome_arquivo = f"avatar_{uuid4().hex}{extensao}"
        pasta = f"static/{usuario}"
        os.makedirs(pasta, exist_ok=True)
        with open(os.path.join(pasta, nome_arquivo), "wb") as destino:
            destino.write(conteudo)
        cursor.execute(
            "INSERT INTO fotos_perfil (usuario_id, nome_arquivo) VALUES (%s, %s) "
            "ON DUPLICATE KEY UPDATE nome_arquivo = VALUES(nome_arquivo)",
            (usuario_id, nome_arquivo),
        )
        conexao.commit()
    return RedirectResponse(url=request.url_for("perfil"), status_code=303)

