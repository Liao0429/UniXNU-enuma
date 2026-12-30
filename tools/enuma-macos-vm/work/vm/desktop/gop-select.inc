// SPDX-License-Identifier: BSD-2-Clause-Patent
// VM-only: ask the existing GOP for a native landscape scanout with a linear framebuffer.
STATIC
VOID
EnumaGuestMode (
  IN EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop
  )
{
  EFI_STATUS Status;
  UINT32 Index, Width, Height, Score, Best, Selected;
  EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *Info;
  UINTN Size;

  if (Gop->Mode->MaxMode > 256) {
    return;
  }
  Selected = Gop->Mode->Mode;
  Best = 0;
  for (Index = 0; Index < Gop->Mode->MaxMode; ++Index) {
    Info = NULL;
    Size = 0;
    Status = Gop->QueryMode (Gop, Index, &Size, &Info);
    if (EFI_ERROR (Status) || (Info == NULL)) {
      continue;
    }
    if (Size >= sizeof (*Info)) {
      Width = Info->HorizontalResolution;
      Height = Info->VerticalResolution;
      UniXNULog ("EnumaVM: GOP mode %u %ux%u format %u stride %u", Index, Width, Height,
                 (UINT32)Info->PixelFormat, Info->PixelsPerScanLine);
      if (((Info->PixelFormat == PixelBlueGreenRedReserved8BitPerColor) ||
           (Info->PixelFormat == PixelRedGreenBlueReserved8BitPerColor)) &&
          (Width >= 1024) && (Width <= 1600) && (Height >= 720) && (Height <= 1024) &&
          (Width > Height) && (Info->PixelsPerScanLine >= Width)) {
        Score = (Width == 1280 && Height == 800) ? 4000000 :
                ((Width == 1280 && Height == 720) ? 3000000 : Width * Height);
        if (Score > Best) {
          Selected = Index;
          Best = Score;
        }
      }
    }
    FreePool (Info);
  }
  if (Selected != Gop->Mode->Mode) {
    Status = Gop->SetMode (Gop, Selected);
    UniXNULog ("EnumaVM: GOP requested %u status %r actual %u", Selected, Status, Gop->Mode->Mode);
  }
}
