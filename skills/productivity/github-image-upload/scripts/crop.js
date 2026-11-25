ObjC.import("AppKit");
function run(argv) {
  const [src, out, x, y, w, h, fmt] = argv;
  const data = $.NSData.dataWithContentsOfFile(src);
  if (data.isNil()) throw new Error("cannot read " + src);
  const rep = $.NSBitmapImageRep.imageRepWithData(data);
  if (rep.isNil()) throw new Error("not an image: " + src);
  const cropped = $.CGImageCreateWithImageInRect(
    rep.CGImage,
    $.CGRectMake(Number(x), Number(y), Number(w), Number(h)),
  );
  if (!cropped) throw new Error("crop failed");
  const outRep = $.NSBitmapImageRep.alloc.initWithCGImage(cropped);
  const type = fmt === "png" ? $.NSBitmapImageFileTypePNG : $.NSBitmapImageFileTypeJPEG;
  const bytes = outRep.representationUsingTypeProperties(type, $());
  if (!bytes.writeToFileAtomically(out, true)) throw new Error("cannot write " + out);
  return out;
}
