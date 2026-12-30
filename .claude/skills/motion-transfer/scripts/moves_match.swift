import Vision
import AVFoundation
let a = CommandLine.arguments
let g = AVAssetImageGenerator(asset: AVURLAsset(url: URL(fileURLWithPath: a[1]))); g.requestedTimeToleranceBefore = .zero; g.requestedTimeToleranceAfter = .zero
var out = Data()
for i in 0..<Int(a[3])! { autoreleasepool {
  let im = try! g.copyCGImage(at: CMTime(value: Int64(i)*2+1, timescale: 32), actualTime: nil)
  let r = VNGeneratePersonSegmentationRequest(); r.qualityLevel = .balanced; r.outputPixelFormat = kCVPixelFormatType_OneComponent8
  try! VNImageRequestHandler(cgImage: im).perform([r]); let b = r.results!.first!.pixelBuffer
  CVPixelBufferLockBaseAddress(b, .readOnly); let w = CVPixelBufferGetWidth(b), h = CVPixelBufferGetHeight(b), s = CVPixelBufferGetBytesPerRow(b), p = CVPixelBufferGetBaseAddress(b)!
  if i == 0 { print(w, h) }
  for y in 0..<h { out.append(p.advanced(by: y*s).assumingMemoryBound(to: UInt8.self), count: w) }
  CVPixelBufferUnlockBaseAddress(b, .readOnly) } }
try! out.write(to: URL(fileURLWithPath: a[2]))
