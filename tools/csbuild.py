"""Build a single-file C# program once and return the command that runs the built dll."""
import os, shutil, subprocess

DOTNET = shutil.which("dotnet") or ("/opt/homebrew/bin/dotnet" if os.path.exists("/opt/homebrew/bin/dotnet") else None)
ENV = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", DOTNET_TieredPGO="0")

CSPROJ = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net{major}.0</TargetFramework>
    <Nullable>disable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <Optimize>true</Optimize>
    <InvariantGlobalization>true</InvariantGlobalization>
    <AssemblyName>prog</AssemblyName>
    <NoWarn>CS8600;CS8602;CS8604;CS8618;CS8625</NoWarn>
  </PropertyGroup>
</Project>
"""

def available():
    return DOTNET is not None

def build(src, workdir):
    """Compile `src` (a .cs file) in `workdir`; returns argv list to run it. Raises on compile error."""
    major = subprocess.run([DOTNET, "--version"], stdout=subprocess.PIPE, env=ENV).stdout.decode().split(".")[0]
    shutil.rmtree(workdir, ignore_errors=True)
    os.makedirs(workdir)
    shutil.copy(src, workdir + "/Program.cs")
    open(workdir + "/prog.csproj", "w").write(CSPROJ.format(major=major))
    p = subprocess.run([DOTNET, "build", "-c", "Release", "-o", workdir + "/out", "--nologo", "-v", "q"],
                       cwd=workdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ENV)
    if p.returncode != 0:
        raise RuntimeError("C# build failed:\n" + p.stdout.decode()[-3000:])
    return [DOTNET, workdir + "/out/prog.dll"]
