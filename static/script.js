
let websocket;
let audioContext;
let microphoneStream;
let microphoneSource;
let audioProcessor;
let muteGain;

let isRecording = false;
let finalTranscript = "";

const startBtn = document.getElementById("startBtn");
const stopBtn = document.getElementById("stopBtn");
const transcriptBox = document.getElementById("transcript");
const statusText = document.getElementById("status");

stopBtn.disabled = true;


// Convert microphone audio to 16 kHz
function resampleAudio(input, inputRate, outputRate) {

    if (inputRate === outputRate) {
        return input;
    }

    const ratio = inputRate / outputRate;
    const outputLength = Math.floor(input.length / ratio);

    const output = new Float32Array(outputLength);

    for (let i = 0; i < outputLength; i++) {

        const start = Math.floor(i * ratio);
        const end = Math.min(
            Math.floor((i + 1) * ratio),
            input.length
        );

        let sum = 0;
        let count = 0;

        for (let j = start; j < end; j++) {
            sum += input[j];
            count++;
        }

        output[i] = count > 0 ? sum / count : 0;
    }

    return output;
}


// Convert Float32 audio to 16-bit PCM
function convertToPCM(audioData) {

    const pcm = new Int16Array(audioData.length);

    for (let i = 0; i < audioData.length; i++) {

        let sample = Math.max(-1, Math.min(1, audioData[i]));

        pcm[i] = sample < 0
            ? sample * 32768
            : sample * 32767;
    }

    return pcm;
}


// Handle messages received from Gemini
function handleGeminiMessage(event) {

    let message;

    try {
        message = JSON.parse(event.data);
    } catch (error) {
        console.error("Invalid server message:", error);
        return;
    }

    if (message.type === "ready") {

        statusText.textContent = "Connected! Speak now.";

    }

    else if (message.type === "interim") {

        const preview = message.text || "";

        transcriptBox.value =
            finalTranscript +
            (finalTranscript ? " " : "") +
            preview;

        transcriptBox.scrollTop = transcriptBox.scrollHeight;

    }

    else if (message.type === "final") {

        const text = (message.text || "").trim();

        if (text) {
            finalTranscript +=
                (finalTranscript ? " " : "") + text;
        }

        transcriptBox.value = finalTranscript;

        transcriptBox.scrollTop = transcriptBox.scrollHeight;

    }

    else if (message.type === "done") {

        statusText.textContent = "Transcription completed!";

        startBtn.disabled = false;
        stopBtn.disabled = true;

        if (websocket) {
            websocket.close();
        }

    }

    else if (message.type === "error") {

        statusText.textContent =
            "Error: " + message.message;

        startBtn.disabled = false;
        stopBtn.disabled = true;

        console.error("Gemini error:", message.message);
    }
}


// Start microphone and Gemini connection
async function startRecording() {

    try {

        finalTranscript = "";
        transcriptBox.value = "";

        statusText.textContent = "Requesting microphone access...";

        startBtn.disabled = true;

        microphoneStream =
            await navigator.mediaDevices.getUserMedia({
                audio: {
                    channelCount: 1,
                    echoCancellation: true,
                    noiseSuppression: true
                }
            });

        const protocol =
            location.protocol === "https:" ? "wss:" : "ws:";

        websocket = new WebSocket(
            `${protocol}//${location.host}/ws/transcribe`
        );

        websocket.binaryType = "arraybuffer";
        websocket.onmessage = handleGeminiMessage;

        // Wait until Gemini is ready
        await new Promise((resolve, reject) => {

            const timeout = setTimeout(() => {
                reject(new Error("Gemini connection timed out."));
            }, 20000);

            const checkReady = (event) => {

                let message;

                try {
                    message = JSON.parse(event.data);
                } catch {
                    return;
                }

                if (message.type === "ready") {
                    clearTimeout(timeout);
                    resolve();
                }

                if (message.type === "error") {
                    clearTimeout(timeout);
                    reject(new Error(message.message));
                }
            };

            websocket.addEventListener(
                "message",
                checkReady
            );

            websocket.addEventListener("error", () => {
                clearTimeout(timeout);
                reject(new Error("WebSocket connection failed."));
            }, { once: true });

        });

        // Create audio processing context
        audioContext = new AudioContext();
        await audioContext.resume();

        microphoneSource =
            audioContext.createMediaStreamSource(microphoneStream);

        audioProcessor =
            audioContext.createScriptProcessor(4096, 1, 1);

        muteGain = audioContext.createGain();
        muteGain.gain.value = 0;

        audioProcessor.onaudioprocess = (event) => {

            if (
                !isRecording ||
                !websocket ||
                websocket.readyState !== WebSocket.OPEN
            ) {
                return;
            }

            const input =
                event.inputBuffer.getChannelData(0);

            const resampled = resampleAudio(
                input,
                audioContext.sampleRate,
                16000
            );

            const pcm = convertToPCM(resampled);

            // Send raw binary PCM audio to Flask
            if (pcm.length > 0) {
                websocket.send(pcm.buffer);
            }
        };

        microphoneSource.connect(audioProcessor);
        audioProcessor.connect(muteGain);
        muteGain.connect(audioContext.destination);

        isRecording = true;

        startBtn.disabled = true;
        stopBtn.disabled = false;

        statusText.textContent =
            "Recording and transcribing live... 🎤";

    } catch (error) {

        console.error("Recording error:", error);

        statusText.textContent = error.message;

        startBtn.disabled = false;
        stopBtn.disabled = true;

        if (microphoneStream) {
            microphoneStream.getTracks().forEach(track => track.stop());
        }

        if (websocket) {
            websocket.close();
        }
    }
}


// Stop recording
async function stopRecording() {

    if (!isRecording) {
        return;
    }

    isRecording = false;

    if (audioProcessor) {
        audioProcessor.disconnect();
        audioProcessor.onaudioprocess = null;
    }

    if (microphoneSource) {
        microphoneSource.disconnect();
    }

    if (muteGain) {
        muteGain.disconnect();
    }

    if (microphoneStream) {
        microphoneStream.getTracks().forEach(track => track.stop());
    }

    if (audioContext && audioContext.state !== "closed") {
        await audioContext.close();
    }

    if (websocket && websocket.readyState === WebSocket.OPEN) {

        websocket.send("STOP");

        statusText.textContent =
            "Finishing your transcription...";

        startBtn.disabled = true;
        stopBtn.disabled = true;

    }
}


// Saving will be connected to MySQL in the next phase

// SAVE - Store transcript in MySQL
async function saveTranscript() {
const transcript = document.getElementById("transcript").value.trim();

if (!transcript) {
    alert("Please record or enter some text before saving!");
    return;
}
    const text = transcriptBox.value.trim();

    if (!text) {
        alert("Please record something first!");
        return;
    }

    try {

        const response = await fetch("/api/transcriptions", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                text: text,
                language: "Auto-detected / Multilingual"
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Unable to save");
        }

        alert(data.message);

        await loadHistory();

    } catch (error) {

        console.error(error);
        alert("Saving failed: " + error.message);
    }
}


// READ - Retrieve saved transcriptions
async function loadHistory() {

    const historyList = document.getElementById("historyList");

    historyList.textContent = "Loading history...";

    try {

        const response = await fetch("/api/transcriptions");
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Unable to load history");
        }

        historyList.replaceChildren();

        if (data.transcriptions.length === 0) {

            historyList.textContent = "No saved transcriptions yet.";
            return;
        }

        data.transcriptions.forEach(record => {

            const card = document.createElement("div");
            card.className = "history-item";

            const text = document.createElement("p");
            text.className = "history-text";
            text.textContent = record.original_text;

            const meta = document.createElement("p");
            meta.className = "history-meta";

            meta.textContent =
                "ID: " + record.id +
                " | Language: " + (record.language || "Unknown") +
                " | Created: " + record.created_at;

            const editButton = document.createElement("button");
            editButton.className = "edit-btn";
            editButton.textContent = "Edit";

            editButton.onclick = () =>
                editTranscript(record.id, record.original_text, record.language);

            const deleteButton = document.createElement("button");
            deleteButton.className = "delete-btn";
            deleteButton.textContent = "Delete";

            deleteButton.onclick = () =>
                deleteTranscript(record.id);

            card.append(text, meta, editButton, deleteButton);

            historyList.appendChild(card);
        });

    } catch (error) {

        console.error(error);
        historyList.textContent = "Unable to load history: " + error.message;
    }
}


// UPDATE - Edit existing transcription
async function editTranscript(id, oldText, oldLanguage) {

    const newText = prompt("Edit your transcription:", oldText);

    if (newText === null) return;

    if (!newText.trim()) {
        alert("Transcription cannot be empty!");
        return;
    }

    try {

        const response = await fetch("/api/transcriptions/" + id, {
            method: "PUT",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                text: newText.trim(),
                language: oldLanguage || "Auto-detected"
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Update failed");
        }

        alert(data.message);

        await loadHistory();

    } catch (error) {

        alert("Update failed: " + error.message);
    }
}


// DELETE - Remove transcription
async function deleteTranscript(id) {

    const confirmed = confirm(
        "Are you sure you want to delete this transcription?"
    );

    if (!confirmed) return;

    try {

        const response = await fetch("/api/transcriptions/" + id, {
            method: "DELETE"
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Delete failed");
        }

        alert(data.message);

        await loadHistory();

    } catch (error) {

        alert("Delete failed: " + error.message);
    }
}


// Load history when the dashboard opens
loadHistory();
function clearTranscript() {
    const transcriptBox = document.getElementById("transcript");

    if (transcriptBox.value.trim() === "") {
        alert("There is no transcript to clear!");
        return;
    }

    const confirmClear = confirm("Are you sure you want to clear the transcript?");

    if (confirmClear) {
        transcriptBox.value = "";
    }
}
