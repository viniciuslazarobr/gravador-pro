# 🎥 GravadorPro — Gravador de Tela, Áudio HD & Recorte em Lote

Aplicativo leve e sem dependências externas para gravar treinamentos online em alta resolução com áudio do sistema + microfone, e recortar áreas/trechos de vídeos em lote.

## ✨ Recursos
- **Gravação em Alta Resolução (Nativa / 4K / 1080p)** com otimização para nitidez de texto/slides (`contentHint = "detail"`).
- **Áudio de Estúdio:** captura o áudio do treinamento (sistema/guia) em 48 kHz estéreo + microfone opcional com filtro de ruído e nivelador inteligente, além de trava automática para você não gravar sem áudio por engano.
- **Modo Dia Inteiro (Disco Direto):** usando `Gravador_Dia_Inteiro.bat` (`servidor_gravacao.py`), o vídeo é gravado direto no disco em tempo real sem encher a memória RAM — aguenta 8 a 12+ horas seguidas.
- **Vídeos sempre adiantáveis (Seek):** corrige automaticamente a duração EBML em arquivos `.webm` no navegador e usa `FFmpeg` no modo servidor.
- **Aba "Importar & Recortar Área":**
  - Importe um ou vários vídeos de uma vez.
  - Desenhe com o mouse a área exata do monitor que deseja manter e aplique em todos os vídeos da fila com 1 clique.
  - Marque início/fim opcional, adiante com `-10s / +10s / +30s / +1m` ou `1x–4x`, e exporte tudo com imagem ótima e áudio preservado.

## 🚀 Como usar
### 1. Online (GitHub Pages / Vercel — amigo só aperta `Ctrl+F5`)
Abra o link publicado no **Google Chrome** ou **Microsoft Edge**. Todo o processamento acontece 100% no computador do usuário, sem enviar vídeos para a internet.

### 2. No seu PC para gravações o dia inteiro (com FFmpeg)
Dê dois cliques em `Gravador_Dia_Inteiro.bat` (requer Python 3; usa `ffmpeg` se instalado para gravação direta em disco e recorte ultra rápido em `.mp4`).

### 3. Modo Portátil (WhatsApp)
Envie `GravadorPro.html` (ou `GravadorPro_WhatsApp.zip`) como Documento no WhatsApp. Basta dar dois cliques para abrir no Chrome/Edge.
