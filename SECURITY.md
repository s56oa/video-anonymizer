# Security and privacy problems

## What to report privately
- The output video, the report or the preview frames show a face or plate that the tool marked as hidden, or data of the source such as location, device or recording time.
- A failure that ends with a video that looks finished although part of it was not processed.
- A crafted video, project file or labels file that runs code or writes outside the output folder.

Use [Report a vulnerability](https://github.com/s56oa/video-anonymizer/security/advisories/new) on GitHub. If that is not available, open an issue that only asks for a private contact, without details.

A face or plate the detector did **not find** is a known limitation, not a vulnerability ([limitations](docs/user-guide.md#limitations-you-should-know)). Those reports are welcome as ordinary issues.

## Never send real footage
Do not attach videos, frames, crops, `*_review_PRIVATE/` folders or file names that reveal a person, date or place, not even in a private report. Describe the problem in words or reproduce it with a synthetic clip. The output of `video-anonymizer info`, without the file name, usually helps.

## Supported versions
Only the latest release gets fixes. This is a personal project, so there is no guaranteed response time.
