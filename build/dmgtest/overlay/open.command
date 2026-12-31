#!/bin/zsh
# 리뷰 화면을 전용 창으로 연다. CutCake 앱(전용 창)이 있으면 그것으로, 없으면 크롬·엣지의 주소창 없는 창으로, 그것도 없으면 기본 브라우저로 연다.  더블클릭해도 됩니다.
P="${1:-/}"
if [ "$CUTCAKE_PLAIN_BROWSER" != "1" ]; then
  for a in "/Applications/CutCake.app" "$HOME/Applications/CutCake.app" "$HOME/Desktop/CutCake.app"; do
    x="$a/Contents/MacOS/CutCake"
    if [ -x "$x" ] && [ "$(head -c 2 "$x" 2>/dev/null)" != "#!" ]; then open -a "$a" --args "$P" && exit 0; fi
  done
  for b in "Google Chrome" "Microsoft Edge" "Brave Browser"; do for d in /Applications "$HOME/Applications"; do
    if [ -d "$d/$b.app" ]; then open -na "$d/$b.app" --args --app="http://cutcake.localhost:8765$P" && exit 0; fi
  done; done
fi
open "http://127.0.0.1:8765$P"
