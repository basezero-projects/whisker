# Contributing to Whisker

Bug reports, fixes, and improvements are welcome.

## Development checks

Before opening a pull request, run the checks for the parts you changed:

- **Backend**: `pytest backend/tests`
- **Frontend**: `cd frontend && npm run build` (runs `tsc --noEmit` and `vite build`)
- **Desktop**: `dotnet build desktop/Whisker.Desktop.csproj`

## Scope notes

- The desktop app currently targets Windows (`win-x64`) using Avalonia WebView2, Win32 Job Objects, and Windows DPAPI for saved API keys.
- Self-hosted Linux/Docker runs through `Dockerfile` and `docker-compose.yml`.
- Pull requests that improve cross-platform desktop support (macOS/Linux keyring storage, native window drag, WebView packaging) are welcome; open an issue first if the change is large so the design aligns before you spend time on it.
