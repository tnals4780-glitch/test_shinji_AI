카툰풍 기계실 화면이 쓰는 파일
- room3d.js: 방과 기계, 먹선. 모양과 무늬는 모두 코드로 만든다. 캐릭터가 탄 카트는 static/cart.js 가 SVG 로 그려 화면 위에 얹는다.
- three.js: three.js 0.188.0 (MIT, three-LICENSE.txt) 에서 room3d.js 가 쓰는 부분만 esbuild 로 묶은 파일.
  room3d.js 에서 새 기능(T.무엇)을 쓰려면 다시 묶어야 한다.
