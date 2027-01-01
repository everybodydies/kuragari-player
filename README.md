# Kuragari player

The video player of [Kuragari](https://github.com/everybodydies/kuragari)'s iPhone app: a copy of [MPVUI](https://github.com/LePips/MPVUI) 0.14.0, for the time until MPVUI has these changes itself.

> ⚠ **Heads up: the changes in this copy are heavily vibe-coded.**
>
> The player itself is MPVUI by Ethan Pippin, and the credit for it goes there. This copy only adds newer libraries and a few fixes that Kuragari needs. Those were mostly written by Claude, so if something breaks here, please report it here and not to MPVUI.

## Licences

The Swift code is under the [MIT License](LICENSE) and the build scripts are under the [GNU LGPL 3](Build/RECIPE_LICENSE), both as in MPVUI.

`Libmpv.xcframework.zip` in the releases contains mpv, FFmpeg and other libraries. As a whole it is under the [GNU GPL 3](Licenses/GPL-3.0.txt), and so is an app that contains it. [Licenses/Libmpv.txt](Licenses/Libmpv.txt) lists every library. Their source code, our patches and the build scripts are in `Libmpv-sources.tar` in the same release.

Everything below is about MPVUI.

# MPVUI

A Swift video player for SwiftUI and [Android](Android/README.md) Compose, backed by mpv.

## Usage

```swift
import MPVUI
import SwiftUI

struct MyVideoPlayer: View {

    @State
    private var player = MPVPlayer()

    let url: URL

    var body: some View {
        MPVVideoPlayer(player: player)
            .task(id: url) { player.load(url) }
    }
}
```

## Development

- [Architecture](Documentation/ARCHITECTURE.md): shared core, platform integration, and build diagrams.
- [Building](Build/BUILD.md): native libraries, local artifact selection, and release candidates.
- [Patches](Build/PATCHES.md): native changes and their purposes.
- [Rendering](Build/RENDERING.md): video output, high dynamic range, and subtitles.
- [Testing](Documentation/TESTING.md): shared core, platform integration, and consumer checks.
