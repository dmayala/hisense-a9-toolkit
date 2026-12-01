# Immutable public nixpkgs source, not <nixpkgs> or a registry/channel lookup.
# Exact resulting compiler/linker versions and Nix closure are recorded by build.py.
let
  source = builtins.fetchTarball {
    url = "https://github.com/NixOS/nixpkgs/archive/c0a89c379b4ac67c7b13b051ddbd4e0dbc9b0eaf.tar.gz";
    sha256 = "sha256-ubcLAcKBDCZjhxw/kH5DL5GdBZQdzLqpkTe7HonvJVs=";
  };
  pkgs = import source { system = "x86_64-linux"; };
  cross = pkgs.pkgsCross.aarch64-multiplatform;
in pkgs.mkShell {
  nativeBuildInputs = [
    cross.buildPackages.gcc14
    cross.buildPackages.binutils
    pkgs.gcc14 pkgs.gnumake pkgs.bc pkgs.bison pkgs.flex pkgs.openssl
    pkgs.perl (pkgs.python3.withPackages (p: [ p.lxml ])) pkgs.elfutils
    pkgs.dtc pkgs.cpio pkgs.kmod pkgs.gzip pkgs.lz4 pkgs.ncurses
    pkgs.pkg-config pkgs.git pkgs.gnutar pkgs.zstd pkgs.e2fsprogs pkgs.zerofree
    pkgs.nix pkgs.bash
  ];
  hardeningDisable = [ "all" ];
}
