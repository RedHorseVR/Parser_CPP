# app/parked/
Work that is half built or no longer wired in, but looks like it could be valuable later. Nothing in Zygote imports anything from here, and Zygote's own test suite never runs these tests.
Each piece has its own folder: the code together, its tests in a `tests\` subfolder, and its own plain runner (`RUN_TESTS.bat`) that runs only that piece. A piece is meant to be lifted out whole (for example to look at it with VFlow); its tests reach the code by its relative place only.
Nothing here is deleted unless the person says so. What is slated for deletion goes to `app\deprecated\`.
This is a soft convention for now ("we do this for now"); it becomes a firm rule once the use cases justify it (DOCTRINE).

| Folder | What | Since |
|---|---|---|
| `chatbot_window\` | The Chatbot in a window of its own, snapped to Zygote (Z 2.19.46 - 2.19.54) | Z 2.19.55 |
