"""The PDF library: one private copy, and a backup that contains it."""

import zipfile
from pathlib import Path

import pytest

from app.core.study.library import LibraryError, StudyLibrary, looks_like_pdf

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<<>>\n%%EOF\n"


@pytest.fixture()
def pdf(tmp_path) -> Path:
    path = tmp_path / "logic book.pdf"
    path.write_bytes(PDF_BYTES)
    return path


def library(tmp_path) -> StudyLibrary:
    return StudyLibrary(tmp_path / "study")


# --------------------------------------------------------------------- copies
def test_a_chosen_pdf_is_copied_into_the_library(tmp_path, pdf):
    lib = library(tmp_path)
    copy = lib.import_pdf(pdf)
    assert copy.copied is True
    assert copy.path.parent == tmp_path / "study"
    assert copy.path.name.startswith("logic_book-")
    assert copy.path.read_bytes() == PDF_BYTES
    assert copy.source == pdf
    # The original is left exactly where he had it.
    assert pdf.exists()


def test_the_same_document_twice_costs_one_file(tmp_path, pdf):
    lib = library(tmp_path)
    first = lib.import_pdf(pdf)
    again = lib.import_pdf(pdf)
    assert again.copied is False
    assert again.path == first.path
    assert len(lib.files()) == 1


def test_a_file_already_in_the_library_is_not_copied_again(tmp_path, pdf):
    lib = library(tmp_path)
    first = lib.import_pdf(pdf)
    inside = lib.import_pdf(first.path)
    assert inside.path == first.path
    assert len(lib.files()) == 1


def test_something_that_is_not_a_pdf_is_refused(tmp_path):
    impostor = tmp_path / "notes.pdf"
    impostor.write_bytes(b"just some text\n")
    with pytest.raises(LibraryError):
        library(tmp_path).import_pdf(impostor)


def test_a_missing_file_is_refused_with_a_sentence(tmp_path):
    with pytest.raises(LibraryError) as caught:
        library(tmp_path).import_pdf(tmp_path / "gone.pdf")
    assert "not there" in str(caught.value)


def test_a_wrong_extension_is_refused(tmp_path):
    path = tmp_path / "scan.png"
    path.write_bytes(PDF_BYTES)
    with pytest.raises(LibraryError):
        library(tmp_path).import_pdf(path)


def test_looks_like_pdf_is_honest_about_a_directory(tmp_path):
    assert looks_like_pdf(tmp_path) is False


def test_prune_removes_only_what_nothing_points_at(tmp_path, pdf):
    lib = library(tmp_path)
    keep = lib.import_pdf(pdf).path
    other = tmp_path / "other.pdf"
    other.write_bytes(PDF_BYTES + b"second")
    drop = lib.import_pdf(other).path
    removed = lib.prune({str(keep)})
    assert removed == [drop]
    assert lib.files() == [keep]


# ------------------------------------------------------- through the service
@pytest.fixture()
def service(tmp_path, monkeypatch):
    import app.service as service_module
    from app.service import AgentService

    # Its own profile, so the library and the backups in one test cannot be
    # seen by the next one.
    monkeypatch.setattr(service_module, "profile_dir", lambda: tmp_path / "profile")
    svc = AgentService(tmp_path / "t.db", concurrency_guard=False, bind_ipc=False)
    svc.start()
    yield svc
    svc.stop(backup=False)


def test_choosing_a_file_for_a_subject_copies_it_and_moves_the_page(service, pdf):
    db = service.db
    # An older profile: the picked path itself, with a page remembered.
    db.set_study_file("منطق", str(pdf), "المنطق.pdf")
    db.set_study_page(str(pdf), "منطق", 42)

    stored = service.set_study_file("منطق", str(pdf), "المنطق.pdf")
    assert Path(stored).parent == service.study_library().root
    info = db.study_file_info("منطق")
    assert info["library_path"] == stored
    assert info["source_path"] == str(pdf)
    assert info["digest"]
    # The page he stopped at followed the document into the library.
    assert db.get_study_page(stored) == 42


def test_an_old_picked_path_is_adopted_on_first_use(service, pdf):
    db = service.db
    db.set_study_file("منطق", str(pdf), "المنطق.pdf")
    adopted = service.adopt_study_file("منطق")
    assert adopted and Path(adopted).parent == service.study_library().root
    assert db.study_file_info("منطق")["library_path"] == adopted
    # Asking twice is free.
    assert service.adopt_study_file("منطق") == adopted
    assert len(service.study_library().files()) == 1


def test_adopting_a_missing_file_leaves_the_row_alone(service):
    db = service.db
    db.set_study_file("منطق", "/nowhere/logic.pdf", "المنطق.pdf")
    assert service.adopt_study_file("منطق") == "/nowhere/logic.pdf"
    assert db.study_file_info("منطق")["library_path"] is None


def test_the_backup_holds_the_database_and_the_documents(service, pdf):
    service.set_study_file("منطق", str(pdf), "المنطق.pdf")
    target = service.backup()
    assert target is not None and target.exists()
    archive = target.with_name(target.stem + "-study.zip")
    assert archive.exists(), "the backup must carry the documents, not just the rows"
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
    assert target.name in names
    assert any(name.startswith("study/") and name.endswith(".pdf") for name in names)


def test_a_profile_with_no_documents_writes_no_archive(service):
    target = service.backup()
    assert target is not None
    assert not target.with_name(target.stem + "-study.zip").exists()
