# Bundled web fonts

The browser loads only the normal-style WOFF2 subsets matching text on the page. Each distribution includes its SIL Open Font License and copyright notice in LICENSE.txt.

* [Pretendard 1.3.9](https://registry.npmjs.org/pretendard/-/pretendard-1.3.9.tgz) uses the original dynamic subsets and stylesheet from dist/web/variable. The stylesheet is named fonts.css here.
* [Fontsource Variable JetBrains Mono 5.3.1](https://registry.npmjs.org/@fontsource-variable/jetbrains-mono/-/jetbrains-mono-5.3.1.tgz) uses the WOFF2 files referenced by index.css. The stylesheet is named fonts.css here and uses the existing CSS family alias JetBrains Mono.

The font binaries are unchanged. When updating a package, verify the registry integrity hash, include its license, and update the versioned directory and template together.
