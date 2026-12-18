<p align="center">
  <a href="https://github.com/sotiak/mono/actions/workflows/ci.yml">
    <img src="https://github.com/sotiak/mono/actions/workflows/ci.yml/badge.svg" alt="CI">
  </a>
  <a href="https://github.com/sotiak/mono/releases/latest">
    <img src="https://img.shields.io/github/v/tag/sotiak/mono?sort=semver" alt="Version">
  </a>
</p>

# Sotiak Mono

Sotiak Monoは、[Recursive Mono](https://github.com/arrowtype/recursive)と[M PLUS 3](https://github.com/coz-m/MPLUS_FONTS)をベースにした、等幅プログラミングフォントです。

- 欧文: Recursive Mono Linear
- 和文: M PLUS 3
- 半角、全角比: 1:2

## Styles

![Sotiak Monoのフォントスタイル](.github/images/specimen-weights-dark.png)

![Sotiak MonoのVariable Fontでウェイトが変化する様子](.github/images/specimen-variable-light.gif)

## Character Sets

![Sotiak Monoの文字セット](.github/images/specimen-characters-dark.png)

| 項目 | 内容 |
| --- | --- |
| 欧文 | Recursive Mono Linear（`MONO=1`、`CASL=0`） |
| 和文 | M PLUS 3（1.12倍、ウェイト調整） |
| ウェイト | Light / Regular / Medium / SemiBold / Bold / ExtraBold / Black |
| イタリック | 9°、全ウェイト |
| リガチャ | Recursiveのコードリガチャをそのまま使用（`dlig`、既定オフ） |
| アイコン | Nerd Fonts（Powerline、Devicons、Font Awesomeなど） |

## Features

| 機能 | 説明 | プレビュー |
| --- | --- | --- |
| リガチャ | Recursiveのコードリガチャをそのまま使用（`dlig`、既定オフ） | |
| Texture Healing | `calt`で`i`・`l`・`t`・`m`の形を調整 | ![Texture Healing](.github/images/specimen-texture-healing.gif) |
| 全角スペースの可視化 | U+3000は既定で可視化。`ss19`で通常の空白に | ![全角スペースの可視化](.github/images/specimen-visible-space.gif) |
| Nerd Fonts | Powerline、Devicons、Font Awesomeなどのアイコン | |
| Recursiveのstylistic sets | `ss01`–`ss12`、`ss20`は[Recursive](https://github.com/arrowtype/recursive)を参照 | |

# Natto（Noto Sans Mono + Noto Sans JP）

![Nattoの見本](.github/images/specimen-natto-dark.png)

## mxproto（0xProto + M PLUS 3）

![mxprotoの見本](.github/images/specimen-mxproto-dark.png)

## Development

- Runtime, system library: Nix
- Python dependencies: uv

### Setup

```sh
direnv allow   # or run; nix develop
uv sync
```

### Build / Test

```sh
uv run build
uv run build-natto
uv run build-mxproto
uv run pytest
fontspector --configuration fontbakery.toml dist/SotiakMono-*[A-Za-z].ttf
fontspector --configuration fontbakery.toml 'dist/SotiakMono[wght].ttf' 'dist/SotiakMono-Italic[wght].ttf'
fontspector --configuration natto-fontbakery.toml dist/Natto-*.ttf
fontspector --configuration mxproto-fontbakery.toml dist/mxproto-*.ttf
```

### Build configuration

`config.toml`でフォントビルド時のパラメータを設定できます。`[sotiak]`はSotiak Monoのイタリック角度、`[sotiak.japanese]`はM PLUS 3の倍率を持ちます。`[japanese]`はNattoのNoto Sans JPの倍率・ウェイト、`[natto]`はNoto Sans Monoのウェイトとイタリックの傾きを持ちます。`[mxproto]`はmxprotoのバージョンとイタリック角度、`[mxproto.japanese]`はM PLUS 3の倍率・ウェイトを持ちます。

### Release publishing

Sotiak Monoは`pyproject.toml`の`project.version`を繰り上げて`v*`タグをpushするとGitHub Releasesに公開されます。Nattoは`config.toml`の`[natto].version`を繰り上げて`natto-v*`タグをpushします。mxprotoは`config.toml`の`[mxproto].version`を繰り上げて`mxproto-v*`タグをpushします。

## ライセンス

SIL Open Font License 1.1。Recursive、M PLUS 3、Noto Sans JP、Noto Sans Mono、0xProto、Nerd Fontsの帰属表示は[assets/licenses](assets/licenses)にあります。

## Credits

- 欧文: [Recursive](https://github.com/arrowtype/recursive)
- 和文: [M PLUS 3](https://github.com/coz-m/MPLUS_FONTS)
- Natto欧文: [Noto Sans Mono](https://fonts.google.com/noto/specimen/Noto+Sans+Mono)
- Natto和文: [Noto Sans JP](https://fonts.google.com/noto/specimen/Noto+Sans+JP)
- mxproto欧文: [0xProto](https://github.com/0xType/0xProto)
- mxproto和文: [M PLUS 3](https://github.com/coz-m/MPLUS_FONTS)
- アイコン: [Nerd Fonts](https://github.com/ryanoasis/nerd-fonts)
