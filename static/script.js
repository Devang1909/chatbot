
const pdfFile = document.getElementById("pdfFile");
const fileName = document.getElementById("fileName");
const uploadBtn = document.getElementById("uploadBtn");
const uploadStatus = document.getElementById("uploadStatus");

const questionForm = document.getElementById("questionForm");
const questionInput = document.getElementById("questionInput");
const chatMessages = document.getElementById("chatMessages");
const clearBtn = document.getElementById("clearBtn");

// PDF select
pdfFile.addEventListener("change", function () {

    const file = this.files[0];

    if (!file) {
        fileName.textContent = "No file selected";
        return;
    }

    if (file.type !== "application/pdf") {
        fileName.textContent = "Please select a PDF file";
        pdfFile.value = "";
        return;
    }

    fileName.textContent = "📄 " + file.name;
    uploadStatus.textContent = "";
});


// PDF upload to Flask backend
uploadBtn.addEventListener("click", async function () {

    const file = pdfFile.files[0];

    if (!file) {
        uploadStatus.textContent = "Please select a PDF first!";
        return;
    }

    const formData = new FormData();
    formData.append("pdf", file);

    uploadBtn.disabled = true;
    uploadStatus.textContent = "Uploading and processing PDF...";

    try {

        const response = await fetch("/upload", {
            method: "POST",
            body: formData
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Upload failed");
        }

        uploadStatus.textContent =
            result.message + " | Pages: " + result.total_pages;

        console.log("PDF Upload Result:", result);

    } catch (error) {

        console.error("Upload Error:", error);
        uploadStatus.textContent = error.message;

    } finally {

        uploadBtn.disabled = false;
    }
});


// Display chat messages
function addMessage(text, type) {

    const message = document.createElement("div");

    message.className = "message " +
        (type === "user" ? "user-message" : "bot-message");

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = type === "user" ? "👤" : "🤖";

    const content = document.createElement("div");
    content.className = "message-content";

    const title = document.createElement("strong");
    title.textContent = type === "user" ? "You" : "AI Assistant";

    const paragraph = document.createElement("p");
    paragraph.textContent = text;

    content.append(title, paragraph);
    message.append(avatar, content);

    chatMessages.appendChild(message);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}


// Chat demo
questionForm.addEventListener("submit", function (event) {

    event.preventDefault();

    const question = questionInput.value.trim();

    if (!question) return;

    addMessage(question, "user");

    addMessage(
        "PDF upload is ready. AI question-answer backend is not connected yet.",
        "bot"
    );

    questionInput.value = "";
});


// Suggested questions
document.querySelectorAll(".suggestion").forEach(function (button) {

    button.addEventListener("click", function () {

        questionInput.value = this.textContent.trim();
        questionInput.focus();

    });

});


// Clear chat
clearBtn.addEventListener("click", function () {

    chatMessages.replaceChildren();

    addMessage("Chat cleared. Ask a new question!", "bot");

});
