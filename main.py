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
conexao = mysql.connector.connect(
    host="localhost",
    user="root",
    password="Ruan0406@",
    database="Avitom"
)
cursor = conexao.cursor()
app = FastAPI()
app.add_middleware(
    SessionMiddleware,
    secret_key="123"
)
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")
@app.api_route("/", methods=["GET", "POST"])

async def home(request: Request):
    esta_logado = bool(request.session.get("id"))
    usuario_id = request.session.get("id")
    nome_pesquisa = (request.query_params.get("nome") or "").strip()
    resultados_pesquisa = []
    posts_seguindo = []
    if esta_logado and nome_pesquisa:
        cursor.execute(
            "SELECT nome FROM usuarios WHERE nome LIKE %s ORDER BY nome LIMIT 20",
            (f"%{nome_pesquisa}%",),
        )
        resultados_pesquisa = [linha[0] for linha in cursor.fetchall()]
    if esta_logado:
        cursor.execute(
            "SELECT posts.id_posts, usuarios.nome, posts.nome_arquivo, posts.curtidas, posts.comentarios "
            "FROM posts JOIN usuarios ON usuarios.id = posts.usuario_id "
            "WHERE posts.usuario_id = %s "
            "OR posts.usuario_id IN ("
            "SELECT seguido_id FROM relacionamentos WHERE seguidor_id = %s) "
            "ORDER BY posts.id_posts DESC LIMIT 50",
            (usuario_id, usuario_id),
        )
        for post_id, autor, nome_arquivo, curtidas, comentarios in cursor.fetchall():
            posts_seguindo.append({
                "id": post_id,
                "autor": autor,
                "imagem": f"/static/{autor}/{nome_arquivo}",
                "curtidas": curtidas,
                "comentarios": (comentarios or "").splitlines(),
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
                "UPDATE posts SET curtidas = curtidas + 1 WHERE id_posts = %s",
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
    return RedirectResponse(url=request.url_for("home"), status_code=303)

@app.get("/usuario/{nome}", name="usuario")
async def pagina_usuario(request: Request, nome: str):
    cursor.execute("SELECT id, nome FROM usuarios WHERE nome = %s", (nome,))
    usuario_encontrado = cursor.fetchone()
    if not usuario_encontrado:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    usuario_id, nome_usuario = usuario_encontrado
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
        "SELECT posts.id_posts, usuarios.nome, posts.nome_arquivo, posts.curtidas, posts.comentarios "
        "FROM posts JOIN usuarios ON usuarios.id = posts.usuario_id "
        "WHERE usuarios.id = %s ORDER BY posts.id_posts DESC",
        (usuario_id,),
    )
    posts = []
    for post_id, autor, nome_arquivo, curtidas, comentarios in cursor.fetchall():
        posts.append({
            "id": post_id,
            "autor": autor,
            "imagem": f"/static/{autor}/{nome_arquivo}",
            "curtidas": curtidas,
            "comentarios": (comentarios or "").splitlines(),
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
        "SELECT usuarios.nome FROM relacionamentos "
        "JOIN usuarios ON usuarios.id = relacionamentos.seguidor_id "
        "WHERE relacionamentos.seguido_id = %s ORDER BY usuarios.nome",
        (usuario_id,),
    )
    seguidores = [linha[0] for linha in cursor.fetchall()]
    cursor.execute(
        "SELECT usuarios.nome FROM relacionamentos "
        "JOIN usuarios ON usuarios.id = relacionamentos.seguido_id "
        "WHERE relacionamentos.seguidor_id = %s ORDER BY usuarios.nome",
        (usuario_id,),
    )
    seguindo = [linha[0] for linha in cursor.fetchall()]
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
                cursor.execute(
                    "UPDATE posts SET curtidas = curtidas + 1 WHERE id_posts = %s",
                    (int(post_id),),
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
    cursor.execute(
        "SELECT posts.id_posts, usuarios.nome, posts.nome_arquivo, posts.curtidas, posts.comentarios "
        "FROM posts JOIN usuarios ON usuarios.id = posts.usuario_id "
        "WHERE posts.usuario_id = %s ORDER BY posts.id_posts DESC",
        (usuario_id,),
    )
    posts = []
    for post_id, autor, nome_arquivo, curtidas, comentarios in cursor.fetchall():
        posts.append({
            "id": post_id,
            "autor": autor,
            "imagem": f"/static/{autor}/{nome_arquivo}",
            "curtidas": curtidas,
            "comentarios": (comentarios or "").splitlines(),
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
            },
    )

