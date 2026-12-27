# Selling what you make, and selling the add-on

This is a plain summary, not legal advice. Have a lawyer check anything important.

## Selling characters made with it

The engines used here all have licenses that allow commercial use:

- **TripoSR**: MIT, code and weights.
- **Pixal3D**: MIT, except its DINOv3 image encoder. The DINOv3 License allows commercial use but bans military, nuclear, espionage, gun and illegal-weapon uses, and use that breaks sanctions.
- **Moves**: made with NVIDIA Kimodo. NVIDIA claims no ownership of outputs.

Characters you export are not covered by the add-on's GPL license.

**The picture is your responsibility.** You need the rights to it, and to any real person, known character, logo or brand in it. A 3D copy of someone else's character is still their character. The "I may use this image commercially" box only writes your answer into the license record; it checks nothing.

Each export has a `.license.json` beside it. Keep it: it shows what made the file, under which licenses, with checksums.

## Left out on purpose

image-to-3dlab also offers these. They are not connected here because of their terms:

- **Hunyuan3D**: its license does not cover the EU, the UK or South Korea.
- **Stable Fast 3D**: needs registration with Stability AI, and a paid license above a revenue limit.

## Selling the add-on

You may charge for it. Because it uses Blender's Python interface, it has to stay under the GPL:

- Buyers must get the source code. The ZIP is the source, so this is already met.
- Buyers may share or resell their copy. You cannot forbid it, and a license key or lock can be removed legally.
- Keep the files in `licenses/` and the credit to image-to-3dlab.

What sells GPL add-ons is what a copy does not include: easy downloads, updates, support, tutorials and sample characters.

For Blender's official extensions site, note that it asks for bundled assets to be public domain (CC0). The motion clips are not, so ask the moderators first or remove `motions/` from that build.

A hosted service that keeps the engines on your server is a different product, with its own terms, privacy and security work. Nothing here provides that.
