# Supply software OpenGL to the Python installation on Windows CI runners.
$archive = Join-Path $env:RUNNER_TEMP mesa.7z
Invoke-WebRequest -Uri https://github.com/mmozeiko/build-mesa/releases/download/26.3.1/mesa-llvmpipe-x64-26.3.1.7z -OutFile $archive
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne '08145a3717e0c1be0d97b74b53070f14eb39cb2f7de22f84fe20d1a581299c12') { throw 'Unexpected Mesa checksum' }
7z x $archive "-o$env:pythonLocation" opengl32.dll libEGL.dll -y
if ($LASTEXITCODE -ne 0) { throw 'Could not extract Mesa' }
"SOFTWARE_OPENGL=$env:pythonLocation\opengl32.dll" >> $env:GITHUB_ENV
