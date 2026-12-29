# INTUITION LAB — One-Click Static Rebuild & GitHub Pages Deploy
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Host "[1/3] Exporting static JSON bundle..."
python "$root\scripts\export_static_bundle.py"

Write-Host "[2/3] Building Vite/React static bundle..."
Push-Location "$root\web"
npm run build
Pop-Location

Write-Host "[3/3] Pushing web/dist to gh-pages branch..."
$tmp = Join-Path $env:TEMP "intuition_gh_pages_deploy"
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
Copy-Item -Recurse "$root\web\dist" $tmp
New-Item -ItemType File -Force (Join-Path $tmp ".nojekyll") | Out-Null

Push-Location $tmp
git init -b gh-pages
git config user.name "raspos"
git config user.email "raspos@gmail.com"
git add -A
git commit -m "deploy: INTUITION LAB static build ($(Get-Date -Format 'yyyy-MM-dd HH:mm'))"
git remote add origin "https://github.com/raspos/intuition.git"
git push -f origin gh-pages
Pop-Location

Write-Host "Done! Live URL: https://raspos.github.io/intuition/"
