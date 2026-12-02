from PIL import Image

img = Image.open('C:/Users/goutham/.gemini/antigravity/brain/977b7494-1e2a-41f7-869f-16b43747167f/browser_sandbox/screenshots/step_703_shot_1_money_flow_desktop_inspect.png')
print("Image size:", img.size)
# The river canvas is located around:
# Left ~ 100 to 900, Top ~ 550 to 900
crop_canvas = img.crop((100, 500, 950, 900))
crop_canvas.save('C:/Users/goutham/.gemini/antigravity/brain/60e630c7-bafb-4d61-92c8-2fad85ffbb1b/evidence/crop_river_canvas.png')
print("Saved crop_river_canvas.png")
