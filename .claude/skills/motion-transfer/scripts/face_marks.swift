import Foundation
import Vision
import CoreImage
let d=CommandLine.arguments[1],m=Int(CommandLine.arguments[2])!,n=Int(CommandLine.arguments[3])!
for (k,f) in try! FileManager.default.contentsOfDirectory(atPath:d).sorted().enumerated() where k%n==m {
 let ci=CIImage(contentsOf:URL(fileURLWithPath:d+"/"+f))!,s=ci.extent.size
 let r=VNDetectFaceLandmarksRequest();try? VNImageRequestHandler(ciImage:ci).perform([r])
 guard let o=(r.results ?? []).max(by:{$0.boundingBox.width<$1.boundingBox.width}),let l=o.landmarks,let i=l.innerLips,let u=l.outerLips,let e1=l.leftEye,let e2=l.rightEye,let ns=l.nose else{continue}
 func c(_ g:VNFaceLandmarkRegion2D)->(CGFloat,CGFloat){let p=g.pointsInImage(imageSize:s);return(p.map{$0.x}.reduce(0,+)/CGFloat(p.count),s.height-p.map{$0.y}.reduce(0,+)/CGFloat(p.count))}
 let a=i.pointsInImage(imageSize:s),h=(a.map{$0.y}.max()!-a.map{$0.y}.min()!)/(o.boundingBox.width*s.width)
 let (x1,y1)=c(e1),(x2,y2)=c(e2),(x3,y3)=c(ns),(x4,y4)=c(u)
 print(f.prefix(4),[x1,y1,x2,y2,x3,y3,x4,y4,o.boundingBox.width*s.width,h*100,CGFloat(o.confidence),CGFloat(o.yaw?.doubleValue ?? 0)].map{String(format:"%.2f",$0)}.joined(separator:" "))
}
