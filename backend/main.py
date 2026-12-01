
import subprocess
import tempfile
import shutil
import csv
import io

from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pymupdf
from PIL import Image, UnidentifiedImageError

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.openapi.utils import get_openapi


# --------------------------------------------------
# APPLICATION SETUP
# --------------------------------------------------

app = FastAPI(title="ConvertHub API")
app.openapi_version = "3.0.2"

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://convert-hub-ten.vercel.app",
],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------
# SETTINGS
# --------------------------------------------------

MAX_FILES = 10
MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_TOTAL_SIZE = 100 * 1024 * 1024

SUPPORTED_CONVERSIONS = {
    "jpg": ["jpg", "png", "webp", "pdf"],
    "jpeg": ["jpg", "png", "webp", "pdf"],
    "png": ["jpg", "png", "webp", "pdf"],
    "webp": ["jpg", "png", "pdf"],
    "pdf": ["pdf", "jpg", "png"],
    "docx": ["pdf", "jpg", "png"],
    "txt": ["pdf", "jpg", "png"],
    "xlsx": ["pdf", "jpg", "png", "csv"],
    "csv": ["pdf", "jpg", "png", "xlsx"],
    "pptx": ["pdf", "jpg", "png"],
}
IMAGE_FORMATS = {"jpg", "jpeg", "png", "webp"}

DOCUMENT_FORMATS = {"docx", "txt", "xlsx", "csv", "pptx"}

OUTPUT_FORMATS = {"pdf", "jpg", "png", "webp", "csv", "xlsx"}


SOFFICE_PATHS = [
    # Windows
    Path(r"C:\Program Files\LibreOffice\program\soffice.com"),
    Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),

    # Linux
    Path("/usr/bin/soffice"),
    Path("/usr/lib/libreoffice/program/soffice"),
]



# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def get_extension(filename):
    return Path(filename or "").suffix.lower().lstrip(".")


def validate_file(extension, content):
    """Check whether an uploaded file is valid."""

    if extension in IMAGE_FORMATS:
        try:
            with Image.open(BytesIO(content)) as image:
                image.verify()
            return True
        except (UnidentifiedImageError, OSError):
            return False

    if extension == "pdf":
        try:
            with pymupdf.open(
                stream=content,
                filetype="pdf"
            ) as document:
                return document.page_count > 0
        except Exception:
            return False

    if extension in {"docx", "xlsx", "pptx"}:
        expected_files = {
            "docx": "word/document.xml",
            "xlsx": "xl/workbook.xml",
            "pptx": "ppt/presentation.xml",
        }

        try:
            with ZipFile(BytesIO(content)) as document:
                return expected_files[extension] in document.namelist()
        except Exception:
            return False

    if extension in {"txt", "csv"}:
        try:
            content.decode("utf-8-sig")
            return True
        except UnicodeDecodeError:
            return False

    return False


def find_soffice():
    """Find the LibreOffice executable."""

    for path in SOFFICE_PATHS:
        if path.exists():
            return str(path)

    found = shutil.which("soffice")

    if found:
        return found

    raise HTTPException(
        500,
        "LibreOffice was not found. Please check its installation."
    )


# --------------------------------------------------
# LIBREOFFICE CONVERSION
# --------------------------------------------------

def run_libreoffice(input_path, output_directory, output_format):
    """Run LibreOffice and return the generated output path."""

    soffice = find_soffice()

    profile_directory = tempfile.mkdtemp(
        prefix="converthub_profile_"
    )

    try:
        command = [
            soffice,
            "--headless",
            f"-env:UserInstallation={Path(profile_directory).as_uri()}",
            "--convert-to",
            output_format,
            "--outdir",
            str(output_directory),
            str(input_path),
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )

        output_extension = output_format.split(":")[0]
        output_path = output_directory / (
            input_path.stem + "." + output_extension
        )

        if result.returncode != 0 or not output_path.exists():
            raise RuntimeError(
                result.stderr[:500]
                or result.stdout[:500]
                or f"LibreOffice could not create {output_extension}."
            )

        return output_path

    finally:
        shutil.rmtree(profile_directory, ignore_errors=True)


def office_to_pdf(content, extension, work_directory, index):
    """Convert DOCX, TXT, XLSX, CSV or PPTX into PDF."""

    input_path = work_directory / f"input_{index}.{extension}"
    input_path.write_bytes(content)

    return run_libreoffice(
        input_path,
        work_directory,
        "pdf",
    )


def excel_to_csv(content, work_directory):
    """Export an Excel workbook to CSV."""

    input_path = work_directory / "spreadsheet.xlsx"
    input_path.write_bytes(content)

    output_path = run_libreoffice(
        input_path,
        work_directory,
        'csv:"Text - txt - csv (StarCalc)":44,34,76,1',
    )

    return output_path.read_bytes()


def csv_to_excel(content, work_directory):
    """Convert a CSV file into an Excel workbook."""

    input_path = work_directory / "spreadsheet.csv"
    input_path.write_bytes(content)

    output_path = run_libreoffice(
        input_path,
        work_directory,
        "xlsx",
    )

    return output_path.read_bytes()


# --------------------------------------------------
# IMAGE TO A4 PDF
# --------------------------------------------------

def image_to_pdf(image_content):
    """
    Convert an image into one A4 PDF page.
    Center the image and fit it proportionally.
    Do not crop or stretch it.
    """

    image = Image.open(BytesIO(image_content))
    image.load()

    if image.mode in ("RGBA", "LA"):
        rgba = image.convert("RGBA")

        background = Image.new(
            "RGB",
            rgba.size,
            "white"
        )

        background.paste(
            rgba,
            mask=rgba.getchannel("A")
        )

        image = background
    else:
        image = image.convert("RGB")

    a4_width = 595.28
    a4_height = 841.89

    image_width, image_height = image.size

    scale = min(
        a4_width / image_width,
        a4_height / image_height
    )

    display_width = image_width * scale
    display_height = image_height * scale

    x = (a4_width - display_width) / 2
    y = (a4_height - display_height) / 2

    image_buffer = BytesIO()
    image.save(image_buffer, format="PNG")

    pdf = pymupdf.open()

    page = pdf.new_page(
        width=a4_width,
        height=a4_height
    )

    page.insert_image(
        pymupdf.Rect(
            x,
            y,
            x + display_width,
            y + display_height
        ),
        stream=image_buffer.getvalue()
    )

    result = pdf.tobytes()
    pdf.close()

    return result


# --------------------------------------------------
# IMAGE FORMAT CONVERSION
# --------------------------------------------------

def convert_image(image_content, output_format):
    """Convert an image into JPG, PNG or WEBP."""

    image = Image.open(BytesIO(image_content))
    image.load()

    output = BytesIO()

    if output_format == "jpg":
        image = image.convert("RGB")
        image.save(
            output,
            format="JPEG",
            quality=90
        )

    elif output_format == "png":
        if image.mode not in ("RGB", "RGBA", "L", "LA"):
            image = image.convert("RGBA")

        image.save(output, format="PNG")

    elif output_format == "webp":
        image = image.convert("RGB")
        image.save(
            output,
            format="WEBP",
            quality=90
        )

    return output.getvalue()


# --------------------------------------------------
# PDF PAGE TO IMAGE
# --------------------------------------------------

def make_pdf_image(page, output_format):
    """Convert one PDF page into JPG or PNG."""

    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(2, 2),
        alpha=False
    )

    png_bytes = pixmap.tobytes("png")

    converted = Image.open(
        BytesIO(png_bytes)
    ).convert("RGB")

    output = BytesIO()

    if output_format == "jpg":
        converted.save(
            output,
            format="JPEG",
            quality=90
        )
    else:
        converted.save(
            output,
            format="PNG"
        )

    return output.getvalue()


def pdf_to_images(pdf_content, output_format):
    """Convert every page of a PDF into an image."""

    converted_files = []

    with pymupdf.open(
        stream=pdf_content,
        filetype="pdf"
    ) as document:

        for page_number, page in enumerate(
            document,
            start=1
        ):
            image_bytes = make_pdf_image(
                page,
                output_format
            )

            converted_files.append(
                (page_number, image_bytes)
            )

    return converted_files


# --------------------------------------------------
# DOCUMENT TO IMAGE
# --------------------------------------------------

def document_to_images(
    content,
    extension,
    output_format,
    work_directory,
    index
):
    """Convert a document to PDF first, then render its pages."""

    pdf_path = office_to_pdf(
        content,
        extension,
        work_directory,
        index
    )

    return pdf_to_images(
        pdf_path.read_bytes(),
        output_format
    )


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "ConvertHub conversion API is running!"
    }


# --------------------------------------------------
# COMPATIBILITY CHECKER
# --------------------------------------------------

@app.post("/check-compatibility")
async def check_compatibility(
    files: list[UploadFile] = File(...)
):
    if not files:
        raise HTTPException(400, "Please upload files.")

    if len(files) > MAX_FILES:
        raise HTTPException(
            400,
            f"Maximum {MAX_FILES} files allowed."
        )

    file_results = []
    common_formats = None
    total_size = 0

    for uploaded_file in files:

        extension = get_extension(uploaded_file.filename)

        content = await uploaded_file.read(MAX_FILE_SIZE + 1)

        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                400,
                f"{uploaded_file.filename} exceeds 25 MB."
            )

        total_size += len(content)

        if total_size > MAX_TOTAL_SIZE:
            raise HTTPException(
                413,
                "Total upload size cannot exceed 100 MB."
            )

        valid = (
            extension in SUPPORTED_CONVERSIONS
            and validate_file(extension, content)
        )

        possible_formats = (
            SUPPORTED_CONVERSIONS.get(extension, [])
            if valid else []
        )

        file_results.append({
            "filename": uploaded_file.filename,
            "input_format": extension or "unknown",
            "valid": valid,
            "possible_formats": possible_formats,
        })

        if common_formats is None:
            common_formats = set(possible_formats)
        else:
            common_formats.intersection_update(possible_formats)

    # CSV and XLSX output are single-file operations.
    if len(files) > 1:
        common_formats = common_formats or set()
        common_formats.discard("csv")
        common_formats.discard("xlsx")

    return {
        "files": file_results,
        "common_output_formats": sorted(common_formats or []),
        "message": (
            "Choose an output format supported by every selected file."
        ),
    }


# --------------------------------------------------
# MAIN CONVERSION ENGINE
# --------------------------------------------------

@app.post("/convert")
async def convert_files(
    files: list[UploadFile] = File(...),
    output_format: str = Form(...),
    output_name: str = Form("converted"),
):

    output_format = output_format.lower().strip()

    # Keep the filename safe and remove any supplied extension.
    output_name = Path(output_name).name
    output_name = Path(output_name).stem.strip()

    if not output_name:
        output_name = "converted"

    if not files:
        raise HTTPException(400, "Please upload files.")

    if len(files) > MAX_FILES:
        raise HTTPException(
            400,
            f"Maximum {MAX_FILES} files allowed."
        )

    if output_format not in OUTPUT_FORMATS:
        raise HTTPException(
            400,
            "Unsupported output format."
        )

    if output_format in {"csv", "xlsx"} and len(files) != 1:
        raise HTTPException(
            400,
            "CSV and XLSX conversion currently supports one file at a time."
        )

    uploaded_items = []
    common_formats = None
    total_size = 0

    # Read and validate uploaded files.
    for uploaded_file in files:

        extension = get_extension(uploaded_file.filename)

        content = await uploaded_file.read(MAX_FILE_SIZE + 1)

        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                400,
                f"{uploaded_file.filename} exceeds 25 MB."
            )

        total_size += len(content)

        if total_size > MAX_TOTAL_SIZE:
            raise HTTPException(
                413,
                "Total upload size cannot exceed 100 MB."
            )

        if extension not in SUPPORTED_CONVERSIONS:
            raise HTTPException(
                400,
                f"{uploaded_file.filename} is unsupported."
            )

        if not validate_file(extension, content):
            raise HTTPException(
                400,
                f"{uploaded_file.filename} is invalid or corrupted."
            )

        possible_formats = SUPPORTED_CONVERSIONS[extension]

        if common_formats is None:
            common_formats = set(possible_formats)
        else:
            common_formats.intersection_update(possible_formats)

        uploaded_items.append({
            "filename": uploaded_file.filename,
            "extension": extension,
            "content": content,
        })

    if len(files) > 1:
        common_formats.discard("csv")
        common_formats.discard("xlsx")

    if output_format not in (common_formats or set()):
        raise HTTPException(
            400,
            f"Selected files cannot all be converted to "
            f"{output_format.upper()}. Available formats: "
            f"{', '.join(sorted(common_formats or [])) or 'none'}."
        )

    try:

        with tempfile.TemporaryDirectory(
            prefix="converthub_"
        ) as temporary_directory:

            work_directory = Path(temporary_directory)

            # --------------------------------------
            # OUTPUT CSV
            # --------------------------------------

            if output_format == "csv":

                item = uploaded_items[0]

                if item["extension"] != "xlsx":
                    raise HTTPException(
                        400,
                        "Only Excel files can be exported to CSV."
                    )

                result = excel_to_csv(
                    item["content"],
                    work_directory
                )

                return StreamingResponse(
                    BytesIO(result),
                    media_type="text/csv",
                    headers={
                        "Content-Disposition":
                            f'attachment; filename="{output_name}.csv"'
                    },
                )

            # --------------------------------------
            # OUTPUT XLSX
            # --------------------------------------

            if output_format == "xlsx":

                item = uploaded_items[0]

                if item["extension"] != "csv":
                    raise HTTPException(
                        400,
                        "Only CSV files can be converted to XLSX."
                    )

                result = csv_to_excel(
                    item["content"],
                    work_directory
                )

                return StreamingResponse(
                    BytesIO(result),
                    media_type=(
                        "application/vnd.openxmlformats-officedocument."
                        "spreadsheetml.sheet"
                    ),
                    headers={
                        "Content-Disposition":
                            f'attachment; filename="{output_name}.xlsx"'
                    },
                )

            # --------------------------------------
            # OUTPUT PDF
            # --------------------------------------

            if output_format == "pdf":

                combined_pdf = pymupdf.open()

                try:

                    for index, item in enumerate(
                        uploaded_items,
                        start=1
                    ):

                        extension = item["extension"]
                        content = item["content"]

                        # Images: one A4 page per image.
                        if extension in IMAGE_FORMATS:

                            pdf_bytes = image_to_pdf(content)

                            with pymupdf.open(
                                stream=pdf_bytes,
                                filetype="pdf"
                            ) as source_pdf:

                                combined_pdf.insert_pdf(source_pdf)

                        # Existing PDF: preserve original page sizes.
                        elif extension == "pdf":

                            with pymupdf.open(
                                stream=content,
                                filetype="pdf"
                            ) as source_pdf:

                                combined_pdf.insert_pdf(source_pdf)

                        # Office documents and text files.
                        elif extension in DOCUMENT_FORMATS:

                            converted_pdf_path = office_to_pdf(
                                content,
                                extension,
                                work_directory,
                                index
                            )

                            with pymupdf.open(
                                converted_pdf_path
                            ) as source_pdf:

                                combined_pdf.insert_pdf(source_pdf)

                    if combined_pdf.page_count == 0:
                        raise HTTPException(
                            400,
                            "No pages were produced."
                        )

                    result = combined_pdf.tobytes()

                finally:
                    combined_pdf.close()

                return StreamingResponse(
                    BytesIO(result),
                    media_type="application/pdf",
                    headers={
                        "Content-Disposition":
                            f'attachment; filename="{output_name}.pdf"'
                    },
                )

            # --------------------------------------
            # OUTPUT JPG, PNG OR WEBP
            # --------------------------------------

            converted_files = []

            for index, item in enumerate(
                uploaded_items,
                start=1
            ):

                extension = item["extension"]
                content = item["content"]

                # Convert image files.
                if extension in IMAGE_FORMATS:

                    image_bytes = convert_image(
                        content,
                        output_format
                    )

                    converted_files.append((
                        f"{output_name}_{index}.{output_format}",
                        image_bytes
                    ))

                # Convert existing PDF pages.
                elif extension == "pdf":

                    pages = pdf_to_images(
                        content,
                        output_format
                    )

                    for page_number, image_bytes in pages:

                        converted_files.append((
                            f"{output_name}_{index}_page_{page_number}.{output_format}",
                            image_bytes
                        ))

                # Convert documents and spreadsheets.
                elif extension in DOCUMENT_FORMATS:

                    pages = document_to_images(
                        content,
                        extension,
                        output_format,
                        work_directory,
                        index
                    )

                    for page_number, image_bytes in pages:

                        converted_files.append((
                            f"{output_name}_{index}_page_{page_number}.{output_format}",
                            image_bytes
                        ))

            if not converted_files:
                raise HTTPException(
                    400,
                    "No output images were produced."
                )

            # --------------------------------------
            # RETURN ONE IMAGE
            # --------------------------------------

            if len(converted_files) == 1:

                filename, content = converted_files[0]

                media_type = (
                    "image/jpeg"
                    if output_format == "jpg"
                    else "image/png"
                    if output_format == "png"
                    else "image/webp"
                )

                return StreamingResponse(
                    BytesIO(content),
                    media_type=media_type,
                    headers={
                        "Content-Disposition":
                            f'attachment; filename="{output_name}.{output_format}"'
                    },
                )

            # --------------------------------------
            # RETURN MULTIPLE IMAGES AS ZIP
            # --------------------------------------

            zip_buffer = BytesIO()

            with ZipFile(
                zip_buffer,
                "w",
                ZIP_DEFLATED
            ) as zip_file:

                for filename, content in converted_files:
                    zip_file.writestr(filename, content)

            zip_buffer.seek(0)

            return StreamingResponse(
                zip_buffer,
                media_type="application/zip",
                headers={
                    "Content-Disposition":
                        f'attachment; filename="{output_name}.zip"'
                },
            )

    except HTTPException:
        raise

    except subprocess.TimeoutExpired:
        raise HTTPException(
            504,
            "Conversion timed out. Please try a smaller file."
        )

    except Exception as error:

        print("Conversion error:", repr(error))

        raise HTTPException(
            500,
            "Conversion failed. Please check your files and try again."
        )


# --------------------------------------------------
# SWAGGER FILE UPLOAD BUTTON FIX
# --------------------------------------------------

def custom_openapi():

    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version="2.0.0",
        routes=app.routes
    )

    schema["openapi"] = "3.0.3"

    for endpoint in [
        "/convert",
        "/check-compatibility"
    ]:

        request_body = schema["paths"][endpoint]["post"][
            "requestBody"
        ]

        multipart_schema = request_body["content"][
            "multipart/form-data"
        ]["schema"]

        body_ref = multipart_schema["$ref"].split("/")[-1]
        body = schema["components"]["schemas"][body_ref]

        body["properties"]["files"] = {
            "type": "array",
            "items": {
                "type": "string",
                "format": "binary"
            }
        }

    app.openapi_schema = schema

    return app.openapi_schema


app.openapi = custom_openapi
