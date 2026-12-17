"""Check that four distinct source quadrants remain separate after cropping."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from PIL import Image

spec=importlib.util.spec_from_file_location("sheet_worker",Path(__file__).resolve().parents[1]/"addon/image_to_model_fbx/sheet_worker.py")
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)

class SheetTest(unittest.TestCase):
    def test_four_distinct_quadrants_and_margins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            img=Image.new("RGB",(100,100),"white")
            colors=["red","green","blue","yellow"]
            for (x,y),color in zip([(10,10),(55,10),(10,55),(55,55)],colors):
                img.paste(color,(x,y,x+35,y+35))
            source=root/"sheet.png";img.save(source)
            tiles=worker.split_sheet(source,root/"tiles",(10,10,10,10),(10,10))
            assert len(tiles)==4
            for p,color in zip(tiles,colors):
                with Image.open(p) as t:
                    assert t.size==(35,35)
                    assert t.getpixel((17,17))==Image.new("RGBA",(1,1),color).getpixel((0,0))
    def test_invalid_margins(self):
        with self.assertRaises(ValueError):
            worker.split_sheet("unused", "unused", (40,0,40,0),(20,0))

if __name__=="__main__":
    unittest.main()
