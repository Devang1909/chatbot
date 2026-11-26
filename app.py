
from flask import Flask, render_template, request, jsonify
from werkzeug.utils import secure_filename
from pypdf import PdfReader
from google import genai
from google.genai import types
from dotenv import load_dotenv
import time
from google.genai import errors
import chromadb
import os
import re
import uuid



# =====================================
# 1. BASIC CONFIGURATION
# =====================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Load .env file from project folder
ENV_FILE = os.path.join(BASE_DIR, ".env")

load_dotenv(
    dotenv_path=ENV_FILE,
    override=True
)
from dotenv import dotenv_values

env_data = dotenv_values(ENV_FILE)

print("ENV FILE FOUND:", os.path.isfile(ENV_FILE))
print("ENV FILE KEYS:", list(env_data.keys()))
print("KEY IN ENV FILE:", bool(env_data.get("GEMINI_API_KEY")))
print("KEY IN ENVIRONMENT:", bool(os.getenv("GEMINI_API_KEY")))

app = Flask(__name__, template_folder="template")

# Absolute folder paths
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
CHROMA_FOLDER = os.path.join(BASE_DIR, "chroma_db")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(CHROMA_FOLDER, exist_ok=True)

app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024

# Gemini API key
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if GEMINI_API_KEY:
    GEMINI_API_KEY = GEMINI_API_KEY.strip()

print("ENV FILE FOUND:", os.path.isfile(ENV_FILE))
print("API KEY LOADED:", bool(GEMINI_API_KEY))

# Gemini models
GENERATION_MODEL = "gemini-3.5-flash-lite"
EMBEDDING_MODEL = "gemini-embedding-001"

EMBEDDING_DIMENSION = 768

# Gemini client
client = (
    genai.Client(api_key=GEMINI_API_KEY)
    if GEMINI_API_KEY
    else None
)



# =====================================
# 2. CHROMADB CONFIGURATION
# =====================================

chroma_client = chromadb.PersistentClient(
    path=CHROMA_FOLDER
)

COLLECTION_NAME = "gemini_pdf_chunks"

collection = chroma_client.get_or_create_collection(
    name=COLLECTION_NAME,
    metadata={"hnsw:space": "cosine"}
)


# =====================================
# 3. CHECK GEMINI CLIENT
# =====================================

def check_gemini():

    if client is None:
        raise RuntimeError(
            "Gemini API key missing. Check your .env file."
        )


# =====================================
# 4. HOME PAGE
# =====================================

@app.route("/")
def home():

    return render_template("index.html")


# =====================================
# 5. TEXT CHUNKING
# =====================================

def split_text(text, chunk_size=1000, overlap=150):

    text = re.sub(r"\s+", " ", text).strip()

    chunks = []

    start = 0

    while start < len(text):

        end = start + chunk_size

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        start = end - overlap

    return chunks


# =====================================
# 6. GENERATE GEMINI EMBEDDINGS
# =====================================

def generate_embeddings(texts, task_type):

    check_gemini()

    embeddings = []

    # Send maximum 50 text inputs per API request
    for start in range(0, len(texts), 50):

        batch = texts[start:start + 50]

        result = client.models.embed_content(

            model=EMBEDDING_MODEL,

            contents=batch,

            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=EMBEDDING_DIMENSION
            )
        )

        if not result.embeddings:
            raise RuntimeError(
                "Gemini returned empty embeddings."
            )

        batch_embeddings = [
            item.values
            for item in result.embeddings
        ]

        embeddings.extend(batch_embeddings)

    return embeddings


# =====================================
# 7. RESET OLD PDF COLLECTION
# =====================================

def reset_collection():

    global collection

    try:
        chroma_client.delete_collection(
            name=COLLECTION_NAME
        )
    except Exception:
        pass

    collection = chroma_client.create_collection(

        name=COLLECTION_NAME,

        metadata={"hnsw:space": "cosine"}
    )


# =====================================
# 8. PDF UPLOAD API
# =====================================

@app.route("/upload", methods=["POST"])
def upload_pdf():

    if "pdf" not in request.files:

        return jsonify({
            "error": "PDF file not found"
        }), 400

    file = request.files["pdf"]

    if file.filename == "":

        return jsonify({
            "error": "Please select a PDF"
        }), 400

    if not file.filename.lower().endswith(".pdf"):

        return jsonify({
            "error": "Only PDF files allowed"
        }), 400

    original_filename = secure_filename(
        file.filename
    )

    if not original_filename:

        return jsonify({
            "error": "Invalid PDF filename"
        }), 400

    # Unique filename
    filename = (
        uuid.uuid4().hex + "_" + original_filename
    )

    file_path = os.path.join(
        UPLOAD_FOLDER,
        filename
    )

    try:

        check_gemini()

        # Save PDF
        file.save(file_path)

        # Read PDF
        reader = PdfReader(file_path)

        # Extract text
        text = ""

        for page in reader.pages:

            text += (
                page.extract_text() or ""
            ) + "\n"

        if not text.strip():

            return jsonify({
                "error": "No readable text found in PDF. Scanned PDFs need OCR."
            }), 400

        # Split extracted text
        chunks = split_text(text)

        if not chunks:

            return jsonify({
                "error": "No text chunks created"
            }), 400

        # Generate document embeddings
        embeddings = generate_embeddings(
            chunks,
            "RETRIEVAL_DOCUMENT"
        )

        # Check embedding count
        if len(embeddings) != len(chunks):

            raise RuntimeError(
                "Embedding count does not match chunk count."
            )

        # Replace previous PDF index
        reset_collection()

        document_id = uuid.uuid4().hex

        # Store chunks and vectors
        collection.add(

            ids=[
                f"{document_id}_{i}"
                for i in range(len(chunks))
            ],

            documents=chunks,

            embeddings=embeddings,

            metadatas=[
                {
                    "filename": original_filename,
                    "chunk_number": i
                }
                for i in range(len(chunks))
            ]
        )

        return jsonify({

            "message": "PDF uploaded and processed successfully!",

            "filename": original_filename,

            "total_pages": len(reader.pages),

            "total_chunks": len(chunks)

        })

    except Exception:

        app.logger.exception(
            "PDF processing failed"
        )

        return jsonify({

            "error": "PDF processing failed. Check backend terminal."

        }), 500



# =====================================
# 9. ASK QUESTION API
# =====================================

@app.route("/ask", methods=["POST"])
def ask_question():

    data = request.get_json(silent=True) or {}

    question = data.get("question", "").strip()

    if not question:
        return jsonify({
            "error": "Please enter a question"
        }), 400

    try:

        print("STEP 1: Question received")

        total_chunks = collection.count()
        print("STEP 2: Total chunks:", total_chunks)

        question_embedding = generate_embeddings(
            [question],
            "QUESTION_ANSWERING"
        )[0]

        print("STEP 3: Embedding generated")

        results = collection.query(
            query_embeddings=[question_embedding],
            n_results=min(4, total_chunks)
        )

        print("STEP 4: ChromaDB search completed")

        documents = results["documents"][0]
        metadatas = results["metadatas"][0]
        print("STEP 5: Documents retrieved:", len(documents))

        
        # Prepare PDF context
        context = "\n\n".join(documents)

        print("STEP 6: Context prepared")

        # Create Gemini prompt
        prompt = f"""
                You are a PDF question-answer assistant.

                Answer the user's question using ONLY the
                information provided in the PDF context.

                If the answer is not available in the PDF,
                clearly say that the PDF does not contain
                the answer.

                Do not invent information.

                PDF CONTEXT:
        {context}

        USER QUESTION:
        {question}

            ANSWER:
                """

        print("STEP 7: Sending request to Gemini")

        
# Gemini API with retry mechanism

        response = None

        for attempt in range(3):
            try:
                print(f"Gemini API Attempt: {attempt + 1}")

                response = client.models.generate_content(
                    model=GENERATION_MODEL,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.2,
                        max_output_tokens=1000
                    )
                )
                break

            except errors.APIError as api_error:
                if api_error.code == 503 and attempt < 2:
                    wait_time = 2 ** (attempt + 1)
                    print(
                        f"Gemini unavailable. Retrying in {wait_time} seconds..."
                    )
                    time.sleep(wait_time)
                else:
                    raise

        if response is None:
            raise RuntimeError("Gemini response not received.")

        answer = response.text or "No answer generated."

        # Get source filenames
        sources = list({
            item["filename"]
            for item in metadatas
            if item and item.get("filename")
        })

        print("STEP 9: Sending answer to frontend")
        return jsonify({
            "answer": answer,
            "sources": sources
        }), 200

    except Exception as e:

        app.logger.exception("Question answering failed")

        return jsonify({
            "error": str(e)
        }), 500



# =====================================
# 10. FILE SIZE ERROR
# =====================================

@app.errorhandler(413)
def file_too_large(error):

    return jsonify({

        "error": "PDF must be smaller than 15 MB"

    }), 413


# =====================================
# 11. RUN FLASK SERVER
# =====================================

if __name__ == "__main__":

    app.run(debug=True)
