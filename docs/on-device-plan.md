# On-device recorded video

Target Ubuntu 24.04 ARM64 with CPU inference. Build on the device once, then
use the workstation's existing SSH config and host keys to upload one clip,
run the existing three-policy comparison, and fetch its complete report.

- Setup uses Ubuntu's FFmpeg development packages and the pinned official
  Linux ARM64 ONNX Runtime archive. Build from the same source revision on
  both computers. A compatible older device also needs to meet the runtime's
  CPU requirements.
- Each invocation gets a unique remote directory in the SSH user's home.
  Keep the clip and report there for troubleshooting and manual recovery.
  The local output must be a new directory and appears after retrieval.
- Use SSH and SCP directly. A resident service, cross-compilation and live
  camera capture add separate deployment or input requirements and are later
  milestones. The wrapper also supports SSH aliases and private networks.
- Validate on Ubuntu ARM64 over real SSH with a recorded clip, check all three
  policies and frame accounting, and rerun local CTest. The container verifies
  software compatibility. Measure physical-device performance separately.

Review resolved two failure cases. Validate the local destination before upload
and print the remote run path before execution so a failed transfer can be
recovered. Keep SSH host verification under the caller's configuration.
