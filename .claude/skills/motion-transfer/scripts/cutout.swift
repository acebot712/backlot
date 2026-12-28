import Foundation
import Vision
import CoreImage
import AppKit
let a=CommandLine.arguments
let ci=CIImage(contentsOf:URL(fileURLWithPath:a[1]))!
let h=VNImageRequestHandler(ciImage:ci)
let r=VNGenerateForegroundInstanceMaskRequest()
try h.perform([r])
let o=r.results!.first!
print("instances",o.allInstances.count)
let b=try o.generateScaledMaskForImage(forInstances:o.allInstances,from:h)
let m=CIImage(cvPixelBuffer:b)
let c=CIContext();try c.writePNGRepresentation(of:m,to:URL(fileURLWithPath:a[2]),format:.L8,colorSpace:CGColorSpace(name:CGColorSpace.linearGray)!)
