
import { useRef, useState } from "react";

const MAX_FILE_SIZE = 25 * 1024 * 1024;
const MAX_FILES = 10;
const API_URL = "https://convert-hub-mtm8.onrender.com";

const ALLOWED_INPUTS = [
  "jpg", "jpeg", "png", "webp",
  "pdf", "docx", "txt",
  "xlsx", "csv", "pptx"
];

function getExtension(filename) {
  const parts = filename.split(".");
  return parts.length > 1 ? parts.pop().toLowerCase() : "";
}

function createNumericFilename() {
  return String(Math.floor(100000 + Math.random() * 900000));
}

export default function FileUploader() {
  const inputRef = useRef(null);
  const compatibilityRequestRef = useRef(0);

  const [files, setFiles] = useState([]);
  const [format, setFormat] = useState("");
  const [filename, setFilename] = useState(createNumericFilename());
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [checkingCompatibility, setCheckingCompatibility] = useState(false);
  const [compatibilityFormats, setCompatibilityFormats] = useState([]);
  const [compatibilityFiles, setCompatibilityFiles] = useState([]);
  const [resultUrl, setResultUrl] = useState("");
  const [resultFilename, setResultFilename] = useState("");

  function clearResult() {
    if (resultUrl) {
      URL.revokeObjectURL(resultUrl);
    }

    setResultUrl("");
    setResultFilename("");
  }

  // SHARE THE CONVERTED FILE USING THE DEVICE SHARE MENU
  async function shareConvertedFile() {
    if (!resultUrl || !resultFilename) return;

    setError("");

    try {
      if (!navigator.share || !navigator.canShare) {
        throw new Error(
          "Direct file sharing is not supported by this browser. Please download the file instead."
        );
      }

      const response = await fetch(resultUrl);
      const blob = await response.blob();

      const sharedFile = new File(
        [blob],
        resultFilename,
        {
          type: blob.type || "application/octet-stream",
        }
      );

      if (!navigator.canShare({ files: [sharedFile] })) {
        throw new Error(
          "Your device does not support sharing this file directly. Please download it instead."
        );
      }

      await navigator.share({
        files: [sharedFile],
        title: "Converted file",
        text: `Here is my converted file: ${resultFilename}`,
      });

      setMessage("Share menu opened successfully!");

    } catch (err) {
      if (err.name === "AbortError") {
        return;
      }

      setError(
        err.message || "Could not share the converted file."
      );
    }
  }

  // CHECK COMPATIBILITY WITH THE BACKEND
  async function checkCompatibility(selectedFiles) {
    const requestId = ++compatibilityRequestRef.current;

    setFormat("");
    setCompatibilityFormats([]);
    setCompatibilityFiles([]);

    if (!selectedFiles.length) {
      setCheckingCompatibility(false);
      return;
    }

    setCheckingCompatibility(true);

    try {
      const formData = new FormData();

      selectedFiles.forEach((file) => {
        formData.append("files", file);
      });

      const response = await fetch(
        `${API_URL}/check-compatibility`,
        {
          method: "POST",
          body: formData,
        }
      );

      const data = await response.json();

      if (requestId !== compatibilityRequestRef.current) return;

      if (!response.ok) {
        throw new Error(
          data.detail || "Could not check file compatibility."
        );
      }

      setCompatibilityFiles(data.files || []);
      setCompatibilityFormats(
        data.common_output_formats || []
      );

    } catch (err) {
      if (requestId === compatibilityRequestRef.current) {
        setCompatibilityFiles([]);
        setCompatibilityFormats([]);

        setError(
          err.message ||
          "Could not connect to the conversion server."
        );
      }
    } finally {
      if (requestId === compatibilityRequestRef.current) {
        setCheckingCompatibility(false);
      }
    }
  }

  function addFiles(selectedFiles) {
    setError("");
    setMessage("");
    clearResult();

    const newFiles = Array.from(selectedFiles || []);
    if (!newFiles.length) return;

    const validFiles = [];
    const errors = [];

    for (const file of newFiles) {
      const extension = getExtension(file.name);

      if (!ALLOWED_INPUTS.includes(extension)) {
        errors.push(
          `${file.name}: unsupported format. Choose JPG, JPEG, PNG, WEBP, PDF, DOCX, TXT, XLSX, CSV or PPTX.`
        );
        continue;
      }

      if (file.size > MAX_FILE_SIZE) {
        errors.push(`${file.name}: exceeds the 25 MB limit.`);
        continue;
      }

      validFiles.push(file);
    }

    const combined = [...files, ...validFiles];

    const unique = combined.filter(
      (file, index, array) =>
        array.findIndex(
          (item) =>
            item.name === file.name &&
            item.size === file.size &&
            item.lastModified === file.lastModified
        ) === index
    );

    if (unique.length > MAX_FILES) {
      errors.push(`Maximum ${MAX_FILES} files allowed.`);
    }

    const finalFiles = unique.slice(0, MAX_FILES);

    setFiles(finalFiles);

    if (errors.length) {
      setError(errors.join(" "));
    }

    checkCompatibility(finalFiles);
  }

  function removeFile(index) {
    const remainingFiles = files.filter((_, i) => i !== index);

    setFiles(remainingFiles);
    setMessage("");
    setError("");
    clearResult();

    checkCompatibility(remainingFiles);
  }

  async function prepareConversion() {
    if (!files.length || !format || !filename.trim()) {
      setError("Please select files, an output format and a filename.");
      return;
    }

    setError("");
    setMessage("");
    clearResult();
    setLoading(true);

    try {
      const formData = new FormData();

      files.forEach((file) => {
        formData.append("files", file);
      });

      formData.append("output_format", format);
      formData.append("output_name", filename.trim());

      const response = await fetch(`${API_URL}/convert`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        let errorMessage = "Conversion failed. Please try again.";

        try {
          const errorData = await response.json();
          errorMessage = errorData.detail || errorMessage;
        } catch {
          // Keep the default error message.
        }

        throw new Error(errorMessage);
      }

      const blob = await response.blob();

      const disposition = response.headers.get("Content-Disposition");
      const filenameMatch = disposition?.match(/filename="?([^";]+)"?/);

      const downloadedFilename =
        filenameMatch?.[1] ||
        `${filename.trim()}.${
          format === "pdf"
            ? "pdf"
            : files.length > 1
            ? "zip"
            : format
        }`;

      const url = URL.createObjectURL(blob);

      setResultUrl(url);
      setResultFilename(downloadedFilename);
      setMessage("Conversion completed successfully!");

    } catch (err) {
      setError(
        err.message ||
        "Could not connect to the conversion server. Make sure the backend is running."
      );
    } finally {
      setLoading(false);
    }
  }

  function clearAll() {
    compatibilityRequestRef.current++;

    clearResult();
    setFiles([]);
    setFormat("");
    setFilename(createNumericFilename());
    setError("");
    setMessage("");
    setCompatibilityFormats([]);
    setCompatibilityFiles([]);
    setCheckingCompatibility(false);

    if (inputRef.current) {
      inputRef.current.value = "";
    }
  }

  const invalidFiles = compatibilityFiles.filter(
    (file) => !file.valid
  );

  return (
    <div className="converter">
      <div
        className="upload-box"
        onClick={() => inputRef.current?.click()}
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          addFiles(event.dataTransfer.files);
        }}
      >
        <div className="upload-symbol">↑</div>

        <h2>Upload your files</h2>
        <p>Choose multiple files or drag and drop them here.</p>

        <small>
          JPG, JPEG, PNG, WEBP, PDF, DOCX, TXT, XLSX, CSV, PPTX
          {" "}· Maximum 10 files · 25 MB each
        </small>

        <input
          ref={inputRef}
          type="file"
          multiple
          hidden
          accept=".jpg,.jpeg,.png,.webp,.pdf,.docx,.txt,.xlsx,.csv,.pptx"
          onClick={(event) => event.stopPropagation()}
          onChange={(event) => {
            addFiles(event.target.files);
            event.target.value = "";
          }}
        />
      </div>

      {error && <p className="error">{error}</p>}

      {files.length > 0 && (
        <div className="file-details">
          <div className="file-list-heading">
            <h3>Selected files ({files.length})</h3>

            <button className="text-button" onClick={clearAll}>
              Remove all
            </button>
          </div>

          {files.map((file, index) => (
            <div
              className="file-row"
              key={`${file.name}-${file.lastModified}-${index}`}
            >
              <div className="file-icon">📄</div>

              <div className="file-info">
                <strong>{file.name}</strong>
                <small>
                  {getExtension(file.name).toUpperCase()} ·{" "}
                  {(file.size / 1024 / 1024).toFixed(2)} MB
                </small>
              </div>

              <button
  type="button"
  className="remove-file"
  onClick={(event) => {
    event.stopPropagation();
    removeFile(index);
  }}
  aria-label={`Remove ${file.name}`}
  disabled={loading}
>
  ×
</button>
            </div>
          ))}

          {invalidFiles.length > 0 && (
            <p className="error">
              Some selected files are invalid or cannot be read:
              {" "}
              {invalidFiles.map((file) => file.filename).join(", ")}
            </p>
          )}

          {files.length < MAX_FILES && (
            <button
              className="add-more-button"
              onClick={() => inputRef.current?.click()}
              disabled={loading}
            >
              + Add more files
            </button>
          )}

          <div className="field-group">
            <h3>Choose one output format</h3>

            {checkingCompatibility ? (
              <p>Checking which formats work with your files...</p>
            ) : compatibilityFormats.length > 0 ? (
              <>
                <p>Available formats for all selected files:</p>

                <div className="formats">
                  {compatibilityFormats.map((item) => (
                    <button
                      key={item}
                      className={format === item ? "selected" : ""}
                      onClick={() => {
                        setFormat(item);
                        setMessage("");
                        clearResult();
                      }}
                      disabled={loading}
                    >
                      {item.toUpperCase()}
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <p className="error">
                No common output format is available for these files.
                Try removing a file or choosing a different combination.
              </p>
            )}
          </div>

          {format && (
            <div className="field-group">
              <h3>Output filename</h3>

              <div className="filename">
                <input
                  value={filename}
                  onChange={(event) => setFilename(event.target.value)}
                  disabled={loading}
                />
                <span>
                  {format === "pdf"
                    ? ".pdf"
                    : files.length > 1 && ["jpg", "png", "webp"].includes(format)
                    ? ".zip (multiple files)"
                    : `.${format}`}
                </span>
              </div>
            </div>
          )}

          <button
            className="convert-button"
            disabled={
              !format ||
              !filename.trim() ||
              loading ||
              checkingCompatibility
            }
            onClick={prepareConversion}
          >
            {loading
              ? "Converting... Please wait"
              : `Convert ${files.length} file${files.length > 1 ? "s" : ""}`}
          </button>

          {loading && (
            <p className="success">
              Your files are being converted. Please wait...
            </p>
          )}

          {message && <p className="success">{message}</p>}

          {resultUrl && (
            <div className="field-group">
              <h3>Your converted file is ready!</h3>

              <a
                className="convert-button"
                href={resultUrl}
                download={resultFilename}
                style={{
                  display: "block",
                  textAlign: "center",
                  textDecoration: "none",
                }}
              >
                ↓ Download {resultFilename}
              </a>

              <button
                className="convert-button"
                type="button"
                onClick={shareConvertedFile}
                style={{ marginTop: "10px" }}
              >
                ↗ Share converted file
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
