# Unpack-Repack-Shantae-HGH.pak
Unpack/repack WayForward .pak files (Wii U big-endian or PC little-endian)
# Needed to use
Python 
pip install pillow numpy  
# to unpack 
python hgh_pak.py unpack shantae.pak fresh 
python hgh_anb.py export fresh/shantae/shantae.anb frames 
# to repack 
python hgh_anb.py import fresh/shantae/shantae.anb frames new.anb 
copy new.anb fresh\shantae\shantae.anb 
python hgh_pak.py pack shantae.pak fresh shantae_mod.pak 
# Note
shantae.anb or other .anb must be in same folder. make a copy of the tool and make the the yourpick.anb have their own folder with the tool inside DON'T MIXED THEM!!!! 
replace the shantae.anb in the command to the .anb you want to use!!! 
