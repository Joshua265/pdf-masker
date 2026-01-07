{
  description = "Local PDF PII masking app (Qt/PySide6 + PyMuPDF + Hugging Face ai4privacy model)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = {
    self,
    nixpkgs,
    flake-utils,
  }:
    flake-utils.lib.eachDefaultSystem (system: let
      pkgs = import nixpkgs {inherit system;};
      python = pkgs.python312;
      py = python.pkgs;
    in {
      packages.default = py.buildPythonApplication {
        pname = "pdf-masker";
        version = "0.1.0";
        src = self;

        pyproject = true;

        # Match your pyproject.toml build backend
        build-system = with py; [setuptools wheel];

        # Runtime Python deps (list the *packages*, not a python.withPackages env)
        dependencies = with py; [
          pyside6
          pymupdf
          gliner
        ];

        # Qt wrapping + runtime plugin
        nativeBuildInputs = [pkgs.kdePackages.wrapQtAppsHook];
        buildInputs = [pkgs.qt6.qtwayland];

        meta.mainProgram = "pdf-masker";
      };

      apps.default = {
        type = "app";
        program = "${self.packages.${system}.default}/bin/pdf-masker";
      };

      devShells.default = pkgs.mkShell {
        packages = [
          (python.withPackages (ps: with ps; [pyside6 pymupdf gliner]))
          pkgs.qt6.qtwayland
          pkgs.ruff
        ];
        shellHook = ''
          echo "Dev shell ready."
          echo "Run: python -m pdf_masker.gui"
        '';
      };
    });
}
