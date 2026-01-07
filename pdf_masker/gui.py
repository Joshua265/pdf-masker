from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional, List

from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressDialog,
    QSpinBox,
    QWidget,
    QGroupBox,
)

from .redact import redact_pdf_bytes

Mode = Literal["black", "label"]


@dataclass
class Job:
    in_path: Path
    out_path: Path
    mode: Mode
    threshold: float
    strip_metadata: bool


class Worker(QObject):
    progress = Signal(int, int, str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, jobs: List[Job]):
        super().__init__()
        self.jobs = jobs
        self._cancel = False

    @Slot()
    def run(self) -> None:
        total_jobs = len(self.jobs)
        for job_idx, job in enumerate(self.jobs, 1):
            if self._cancel:
                break

            try:
                os.environ["PII_SCORE_THRESHOLD"] = str(job.threshold)
                pdf_bytes = job.in_path.read_bytes()

                def cancel_flag() -> bool:
                    return self._cancel

                def cb(cur: int, total: int, msg: str) -> None:
                    # Adjust progress to reflect overall batch progress
                    overall_cur = (job_idx - 1) * total + cur
                    overall_total = total_jobs * total
                    self.progress.emit(
                        overall_cur,
                        overall_total,
                        f"[{job_idx}/{total_jobs}] {msg}",
                    )

                out_bytes = redact_pdf_bytes(
                    pdf_bytes,
                    mode=job.mode,
                    strip_metadata=job.strip_metadata,
                    progress_cb=cb,
                    cancel_flag=cancel_flag,
                )
                job.out_path.write_bytes(out_bytes)

                if total_jobs == 1:
                    self.finished.emit(str(job.out_path))
                else:
                    self.progress.emit(
                        job_idx,
                        total_jobs,
                        f"Completed {job_idx}/{total_jobs} files",
                    )

            except Exception as e:
                self.failed.emit(
                    f"Error processing {job.in_path.name}: {str(e)}"
                )
                if total_jobs == 1:
                    return

        if not self._cancel and total_jobs > 1:
            self.finished.emit(f"Completed {total_jobs} files")

    def cancel(self) -> None:
        self._cancel = True


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("pdf-masker (Qt)")

        # Mode selection
        self.process_mode = QComboBox()
        self.process_mode.addItems(["Single File", "Directory"])
        self.process_mode.currentTextChanged.connect(self.on_mode_changed)

        # Single file inputs
        self.in_edit = QLineEdit()
        self.out_edit = QLineEdit()

        pick_in = QPushButton("Choose…")
        pick_in.clicked.connect(self.pick_input)
        pick_out = QPushButton("Choose…")
        pick_out.clicked.connect(self.pick_output)

        # Directory inputs (initially hidden)
        self.dir_in_edit = QLineEdit()
        self.dir_out_edit = QLineEdit()

        pick_dir_in = QPushButton("Choose…")
        pick_dir_in.clicked.connect(self.pick_input_dir)
        pick_dir_out = QPushButton("Choose…")
        pick_dir_out.clicked.connect(self.pick_output_dir)

        # Options
        self.mode = QComboBox()
        self.mode.addItems(["black", "label"])

        self.threshold = QSpinBox()
        self.threshold.setRange(0, 100)
        self.threshold.setValue(
            int(float(os.environ.get("PII_SCORE_THRESHOLD", "0.5")) * 100)
        )
        self.threshold.setSuffix(" %")
        self.threshold.setToolTip(
            "Model score threshold. Higher = fewer matches."
        )

        self.strip_metadata = QCheckBox("Strip document metadata")
        self.strip_metadata.setChecked(True)
        self.strip_metadata.setToolTip(
            "Remove author, creator, and other metadata from the PDF"
        )

        self.run_btn = QPushButton("Mask PDF")
        self.run_btn.clicked.connect(self.start)

        # Layout
        grid = QGridLayout()

        # Mode selection
        grid.addWidget(QLabel("Process Mode"), 0, 0)
        grid.addWidget(self.process_mode, 0, 1)

        # Single file group
        self.single_file_group = QGroupBox("Single File")
        single_layout = QGridLayout()
        single_layout.addWidget(QLabel("Input PDF"), 0, 0)
        single_layout.addWidget(self.in_edit, 0, 1)
        single_layout.addWidget(pick_in, 0, 2)
        single_layout.addWidget(QLabel("Output PDF"), 1, 0)
        single_layout.addWidget(self.out_edit, 1, 1)
        single_layout.addWidget(pick_out, 1, 2)
        self.single_file_group.setLayout(single_layout)
        grid.addWidget(self.single_file_group, 1, 0, 1, 3)

        # Directory group
        self.dir_group = QGroupBox("Directory")
        dir_layout = QGridLayout()
        dir_layout.addWidget(QLabel("Input Directory"), 0, 0)
        dir_layout.addWidget(self.dir_in_edit, 0, 1)
        dir_layout.addWidget(pick_dir_in, 0, 2)
        dir_layout.addWidget(QLabel("Output Directory"), 1, 0)
        dir_layout.addWidget(self.dir_out_edit, 1, 1)
        dir_layout.addWidget(pick_dir_out, 1, 2)
        self.dir_group.setLayout(dir_layout)
        grid.addWidget(self.dir_group, 2, 0, 1, 3)
        self.dir_group.hide()  # Initially hidden

        # Options
        grid.addWidget(QLabel("Mode"), 3, 0)
        grid.addWidget(self.mode, 3, 1)

        grid.addWidget(QLabel("Threshold"), 4, 0)
        grid.addWidget(self.threshold, 4, 1)

        grid.addWidget(self.strip_metadata, 5, 1)

        grid.addWidget(self.run_btn, 6, 1)

        info = QLabel(
            "Tip: First run downloads the model. Works best for PDFs with a"
            " text layer.\nScanned PDFs require OCR first."
        )
        info.setWordWrap(True)
        grid.addWidget(info, 7, 0, 1, 3)

        w = QWidget()
        w.setLayout(grid)
        self.setCentralWidget(w)

        self._thread: Optional[QThread] = None
        self._worker: Optional[Worker] = None
        self._progress: Optional[QProgressDialog] = None

    def on_mode_changed(self, mode: str) -> None:
        if mode == "Single File":
            self.single_file_group.show()
            self.dir_group.hide()
            self.run_btn.setText("Mask PDF")
        else:
            self.single_file_group.hide()
            self.dir_group.show()
            self.run_btn.setText("Mask All PDFs")

    def pick_input(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select PDF", "", "PDF (*.pdf)"
        )
        if not path:
            return
        self.in_edit.setText(path)
        p = Path(path)
        out = p.with_name(f"masked-{p.name}")
        self.out_edit.setText(str(out))

    def pick_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save masked PDF as…", "", "PDF (*.pdf)"
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        self.out_edit.setText(path)

    def pick_input_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select Input Directory")
        if not path:
            return
        self.dir_in_edit.setText(path)
        # Suggest output directory
        p = Path(path)
        out = p.parent / f"{p.name}-masked"
        self.dir_out_edit.setText(str(out))

    def pick_output_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Select Output Directory"
        )
        if not path:
            return
        self.dir_out_edit.setText(path)

    def _find_pdf_files(self, directory: Path) -> List[Path]:
        """Recursively find all PDF files in directory."""
        pdf_files = []
        for pdf_path in directory.rglob("*.pdf"):
            if pdf_path.is_file():
                pdf_files.append(pdf_path)
        return pdf_files

    def _create_jobs_from_ui(self) -> List[Job]:
        mode_text = self.process_mode.currentText()
        mode: Mode = "black" if self.mode.currentText() == "black" else "label"
        threshold = float(self.threshold.value()) / 100.0
        strip_metadata = self.strip_metadata.isChecked()

        jobs = []

        if mode_text == "Single File":
            in_path = Path(self.in_edit.text().strip())
            out_path = Path(self.out_edit.text().strip())

            if not in_path.exists():
                raise ValueError("Input PDF does not exist.")
            if in_path.suffix.lower() != ".pdf":
                raise ValueError("Input must be a .pdf file.")
            if not out_path.parent.exists():
                raise ValueError("Output directory does not exist.")

            jobs.append(
                Job(
                    in_path=in_path,
                    out_path=out_path,
                    mode=mode,
                    threshold=threshold,
                    strip_metadata=strip_metadata,
                )
            )
        else:
            # Directory mode
            in_dir = Path(self.dir_in_edit.text().strip())
            out_dir = Path(self.dir_out_edit.text().strip())

            if not in_dir.exists() or not in_dir.is_dir():
                raise ValueError("Input directory does not exist.")

            # Auto-create output directory if it doesn't exist
            if not out_dir.exists():
                out_dir.mkdir(parents=True, exist_ok=True)

            pdf_files = self._find_pdf_files(in_dir)
            if not pdf_files:
                raise ValueError("No PDF files found in input directory.")

            for pdf_path in pdf_files:
                # Preserve directory structure relative to input directory
                relative_path = pdf_path.relative_to(in_dir)
                out_path = out_dir / relative_path

                # Create subdirectories if needed
                out_path.parent.mkdir(parents=True, exist_ok=True)

                # Add prefix to filename
                out_path = out_path.with_name(f"masked-{out_path.name}")

                jobs.append(
                    Job(
                        in_path=pdf_path,
                        out_path=out_path,
                        mode=mode,
                        threshold=threshold,
                        strip_metadata=strip_metadata,
                    )
                )

        return jobs

    def start(self) -> None:
        try:
            jobs = self._create_jobs_from_ui()
        except Exception as e:
            QMessageBox.critical(self, "Invalid input", str(e))
            return

        self.run_btn.setEnabled(False)

        total_files = len(jobs)
        if total_files > 1:
            progress_text = f"Processing {total_files} PDFs..."
        else:
            progress_text = "Loading model and processing…"

        self._progress = QProgressDialog(progress_text, "Cancel", 0, 0, self)
        self._progress.setWindowTitle("Working")
        self._progress.setMinimumDuration(0)
        self._progress.canceled.connect(self.cancel)

        self._thread = QThread(self)
        self._worker = Worker(jobs)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self.on_progress)
        self._worker.finished.connect(self.on_done)
        self._worker.failed.connect(self.on_error)

        self._thread.start()
        self._progress.show()

    def cancel(self) -> None:
        if self._worker:
            self._worker.cancel()

    @Slot(int, int, str)
    def on_progress(self, cur: int, total: int, msg: str) -> None:
        if not self._progress:
            return
        self._progress.setMaximum(max(total, 1))
        self._progress.setValue(min(cur, total))
        self._progress.setLabelText(msg)

    @Slot(str)
    def on_done(self, out_path: str) -> None:
        self.cleanup_worker()
        QMessageBox.information(self, "Done", out_path)

    @Slot(str)
    def on_error(self, err: str) -> None:
        self.cleanup_worker()
        QMessageBox.critical(self, "Error", err)

    def cleanup_worker(self) -> None:
        if self._progress:
            self._progress.close()
            self._progress = None
        if self._thread:
            self._thread.quit()
            self._thread.wait(5000)
            self._thread = None
        self._worker = None
        self.run_btn.setEnabled(True)


def main() -> None:
    app = QApplication(sys.argv)
    win = MainWindow()
    win.resize(720, 320)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
